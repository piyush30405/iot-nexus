"""T-IAM-015 unit parts: RFC 6238 vectors, step window, AES-GCM seed encryption, recovery codes."""

import base64
import uuid
from datetime import UTC, datetime

import pytest
from cryptography.exceptions import InvalidTag

from iotnexus.identity import recovery_codes, totp
from iotnexus.identity.crypto import SeedCipher

RFC_SECRET = b"12345678901234567890"  # RFC 6238 Appendix B, SHA-1 seed
RFC_VECTORS = [
    (59, "94287082"),
    (1111111109, "07081804"),
    (1111111111, "14050471"),
    (1234567890, "89005924"),
    (2000000000, "69279037"),
    (20000000000, "65353130"),
]


@pytest.mark.parametrize(("unix", "expected"), RFC_VECTORS)
def test_rfc6238_sha1_vectors(unix: int, expected: str) -> None:
    assert totp.hotp(RFC_SECRET, unix // 30, digits=8) == expected


def test_match_step_accepts_one_step_of_drift_and_nothing_else() -> None:
    secret = totp.new_secret()
    now = datetime(2026, 12, 31, 12, 0, 15, tzinfo=UTC)
    step = totp.step_of(now)
    for delta in (-1, 0, 1):
        assert totp.match_step(secret, totp.hotp(secret, step + delta), now) == step + delta
    for delta in (-2, 2):
        assert totp.match_step(secret, totp.hotp(secret, step + delta), now) is None
    for bad in ("", "12345", "1234567", "abcdef", "12 456"):
        assert totp.match_step(secret, bad, now) is None


def test_otpauth_uri_and_qr_carry_the_secret_only_in_the_uri() -> None:
    secret = totp.new_secret()
    uri = totp.otpauth_uri(secret, "admin@example.test")
    assert uri.startswith("otpauth://totp/IoT%20Nexus%3Aadmin%40example.test?")
    assert f"secret={totp.b32(secret)}" in uri and "digits=6" in uri and "period=30" in uri
    svg = totp.qr_svg(uri)
    assert svg.startswith("<svg") and "http" not in svg.replace("http://www.w3.org", "")


def test_seed_cipher_round_trip_and_binding() -> None:
    key = bytes(range(32))
    cipher = SeedCipher(key)
    alice, bob = uuid.uuid4(), uuid.uuid4()
    secret = totp.new_secret()
    blob = cipher.encrypt(alice, secret)
    assert secret not in blob and len(blob) == 12 + 20 + 16
    assert cipher.decrypt(alice, blob, cipher.key_id) == secret
    assert cipher.encrypt(alice, secret) != blob  # fresh nonce every time
    with pytest.raises(InvalidTag):
        cipher.decrypt(bob, blob, cipher.key_id)  # AAD binds the seed to its user
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(InvalidTag):
        cipher.decrypt(alice, tampered, cipher.key_id)
    with pytest.raises(InvalidTag):
        SeedCipher(bytes(32)).decrypt(alice, blob, 1)  # another key
    with pytest.raises(ValueError, match="key id"):
        cipher.decrypt(alice, blob, 2)
    assert "key" not in repr(cipher).replace("key_id", "")


def test_recovery_codes_are_strong_unique_and_normalised() -> None:
    codes = recovery_codes.generate()
    assert len(codes) == 10 and len(set(codes)) == 10
    for code in codes:
        assert len(code) == 16 and len(base64.b32decode(code)) == 10  # 80 bits
        shown = recovery_codes.display(code)
        assert shown.count("-") == 3
        assert recovery_codes.normalise(shown.lower()) == code
    assert recovery_codes.normalise("not-a-code") is None
    cipher = SeedCipher(bytes(range(32)))
    u = uuid.uuid4()
    assert cipher.recovery_code_mac(u, codes[0]) != cipher.recovery_code_mac(uuid.uuid4(), codes[0])
