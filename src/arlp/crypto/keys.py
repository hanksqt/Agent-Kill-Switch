"""Ed25519 keys and the files they are in.

Copied from Agent-Border-Router src/abr/crypto/keys.py, commit 1e014c5. Changed: without key IDs
and the key store, and public keys are hex.
"""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def new_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


def private_from_seed(seed: bytes) -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(seed)


def public_hex(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes_raw().hex()


def load_public(text: str) -> Ed25519PublicKey:
    """From 64 hex digits, as they are in a configuration."""
    if not re.fullmatch("[0-9a-f]{64}", text):
        # Without the text, because somebody may have taken the private key by mistake
        raise ValueError("not a public key (64 hex digits in lower case)")
    return Ed25519PublicKey.from_public_bytes(bytes.fromhex(text))


def write_private(path: Path, data: bytes) -> None:
    """Create a file that only its owner can read. Never overwrites one that exists."""
    # The mode is set at creation: a chmod afterwards would leave a moment to read the file.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
    except OSError:
        path.unlink()  # half a key is of no use, and the next try would find the file in its way
        raise


def save_private(path: Path, key: Ed25519PrivateKey) -> None:
    write_private(path, base64.b64encode(key.private_bytes_raw()) + b"\n")


def load_private(path: Path) -> Ed25519PrivateKey:
    try:
        return private_from_seed(base64.b64decode(path.read_bytes().strip(), validate=True))
    except ValueError:  # the reason could show a part of the key
        raise ValueError(f"{path}: not a private key (32 octets in base64)") from None
