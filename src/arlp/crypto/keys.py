"""Ed25519 keys and the files they are in.

Copied from Agent-Border-Router src/abr/crypto/keys.py, commit 1e014c5. Changed: without key IDs
and the key store, public keys are hex, and those that anybody can sign for are refused.
"""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

# The points of small order, by their y. The third one satisfies d*y^4 + 2*y^2 = 1 on the curve
_P = 2**255 - 19
_D = -121665 * pow(121666, -1, _P) % _P
_Y = 2707385501144840649318225287225658788936804267575313519463743609750303402022
_WEAK = {0, 1, _Y, _P - _Y, _P - 1}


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
    if is_weak(bytes.fromhex(text)):
        raise ValueError("not a public key: anybody could make signatures for this one")
    if not _is_point(bytes.fromhex(text)):
        raise ValueError("not a public key: no point of the curve belongs to it")
    return Ed25519PublicKey.from_public_bytes(bytes.fromhex(text))


def is_weak(public: bytes) -> bool:
    """Whether signatures for this key can be made without a private key. No real key is like
    that, but 32 zero octets are, and somebody could leave them where a key belongs."""
    return int.from_bytes(public, "little") % 2**255 % _P in _WEAK


def _is_point(public: bytes) -> bool:
    """Whether there is an x for this y. The library only finds out when it checks a signature, and
    then a node with a mistyped key would stay closed without a word."""
    y = int.from_bytes(public, "little") % 2**255
    square = (y * y - 1) * pow(_D * y * y + 1, -1, _P) % _P
    return pow(square, (_P - 1) // 2, _P) <= 1  # Euler's criterion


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
