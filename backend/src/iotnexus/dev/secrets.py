"""Generate a local .env from .env.example. Secret values are never printed (DEPLOYMENT_STRATEGY §3)."""

import os
import secrets
from pathlib import Path

PLACEHOLDER = "__GENERATE__"


def init_secrets(example: Path, target: Path) -> int:
    """Write target with every KEY=__GENERATE__ replaced by a random value. Refuses to overwrite."""
    lines, generated = [], 0
    for line in example.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#") and value.strip() == PLACEHOLDER:
            line = f"{key}={secrets.token_urlsafe(32)}"
            generated += 1
        lines.append(line)
    # O_EXCL: never overwrite an existing .env (it may hold credentials already used by local volumes).
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return generated
