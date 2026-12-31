"""Encryption of TOTP seeds and keyed hashing of recovery codes under IOTN_DATA_KEY (C-6.1, P2-9, P2-10).

Seed ciphertext layout: 12-byte random nonce || AES-256-GCM ciphertext+tag. The key id is stored in its
own column so keys can rotate. AAD binds the ciphertext to the user, so it cannot be moved to another row.
The key never leaves this object and is never logged.
"""

import hashlib
import hmac
import os
import uuid

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_BYTES = 12


class SeedCipher:
    def __init__(self, key: bytes, key_id: int = 1) -> None:
        if len(key) != 32:
            raise ValueError("data key must be 256 bits")
        self._aead = AESGCM(key)
        self._mac_key = hmac.new(key, b"iotnexus/recovery-codes/v1", hashlib.sha256).digest()
        self.key_id = key_id

    def __repr__(self) -> str:
        return f"SeedCipher(key_id={self.key_id})"

    @staticmethod
    def _aad(user_id: uuid.UUID) -> bytes:
        return b"iotnexus/totp/v1:" + user_id.bytes

    def encrypt(self, user_id: uuid.UUID, secret: bytes) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        return nonce + self._aead.encrypt(nonce, secret, self._aad(user_id))

    def decrypt(self, user_id: uuid.UUID, blob: bytes, key_id: int) -> bytes:
        if key_id != self.key_id:
            raise ValueError("unknown data key id")
        return self._aead.decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], self._aad(user_id))

    def recovery_code_mac(self, user_id: uuid.UUID, code: str) -> bytes:
        return hmac.new(self._mac_key, user_id.bytes + code.encode("ascii"), hashlib.sha256).digest()
