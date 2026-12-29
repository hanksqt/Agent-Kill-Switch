"""Ed25519 keys and the files they are in.

Copied from Agent-Border-Router tests/unit/test_keys.py, commit 1e014c5. Changed: there are no key
IDs and no store of keys here, and the tests of public keys and of a full disk are new.
"""

import base64
import os
import resource
import stat

import pytest
from support.cases import WEAK_KEYS

from arlp.crypto.keys import (
    load_private,
    load_public,
    new_key,
    private_from_seed,
    public_hex,
    save_private,
    write_private,
)

# Seed octet and public key from Section 3.26
VECTORS = {
    "soc1": (0x01, "8a88e3dd7409f195fd52db2d3cba5d72ca6709bf1d94121bf3748801b40f6f5c"),
    "soc2": (0x02, "8139770ea87d175f56a35466c34c7ecccb8d8a91b4ee37a25df60f5b8fc9b394"),
    "gw1": (0x11, "d04ab232742bb4ab3a1368bd4615e4e6d0224ab71a016baf8520a332c9778737"),
}


@pytest.mark.parametrize("name", VECTORS)
def test_the_public_key_matches_the_test_vectors(name):
    seed, public = VECTORS[name]
    assert public_hex(private_from_seed(bytes([seed]) * 32)) == public


def test_a_private_key_survives_the_way_through_a_file(tmp_path):
    key = new_key()
    save_private(tmp_path / "signing.key", key)
    assert load_private(tmp_path / "signing.key").private_bytes_raw() == key.private_bytes_raw()


def test_two_new_keys_are_different():
    assert public_hex(new_key()) != public_hex(new_key())


def test_private_files_are_never_readable_by_others_whatever_the_umask_is(tmp_path):
    old = os.umask(0)
    try:
        write_private(tmp_path / "signing.key", b"secret")
    finally:
        os.umask(old)
    assert stat.S_IMODE((tmp_path / "signing.key").stat().st_mode) == 0o600


def test_a_full_disk_leaves_no_half_key_behind(tmp_path):
    before = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (10, before[1]))
    try:
        with pytest.raises(OSError, match="File too large"):
            save_private(tmp_path / "signing.key", new_key())
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, before)
    save_private(tmp_path / "signing.key", new_key())  # the next try is not in its own way


def test_an_existing_private_file_is_never_overwritten(tmp_path):
    write_private(tmp_path / "signing.key", b"first")
    with pytest.raises(FileExistsError):
        write_private(tmp_path / "signing.key", b"second")
    assert (tmp_path / "signing.key").read_bytes() == b"first"


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not base64!",
        b"\xff\xfe",
        base64.b64encode(b"x" * 31),
        base64.b64encode(b"x" * 33),
        b"!" + base64.b64encode(b"x" * 32),
    ],
)
def test_a_broken_key_file_is_refused_without_showing_its_content(tmp_path, content):
    (tmp_path / "signing.key").write_bytes(content)
    with pytest.raises(ValueError, match=r"signing\.key: not a private key") as error:
        load_private(tmp_path / "signing.key")
    assert not content or content.decode(errors="replace") not in str(error.value)
    assert error.value.__suppress_context__  # a traceback would show the first error too


def test_a_public_key_is_64_hex_digits():
    public = VECTORS["soc1"][1]
    assert load_public(public).public_bytes_raw().hex() == public


@pytest.mark.parametrize(
    "text",
    [
        "",
        "8a88e3dd",
        VECTORS["soc1"][1].upper(),
        VECTORS["soc1"][1] + "\n",
        " " + VECTORS["soc1"][1][1:],
        VECTORS["soc1"][1] + "00",
        "zz" * 32,
    ],
)
def test_everything_else_is_not_a_public_key(text):
    with pytest.raises(ValueError, match="not a public key") as error:
        load_public(text)
    assert not text or text not in str(error.value)  # it could be a private key


@pytest.mark.parametrize("key", WEAK_KEYS)
def test_a_key_that_anybody_can_sign_for_is_not_a_public_key(key):
    with pytest.raises(ValueError, match="not a public key") as error:
        load_public(key.hex())
    assert key.hex() not in str(error.value)


def test_half_of_all_numbers_are_no_public_key():
    """No point of the curve has this y, so a mistyped key is often seen when it is loaded."""
    texts = [y.to_bytes(32, "little").hex() for y in range(2, 40)]
    refused = []
    for text in texts:
        try:
            load_public(text)
        except ValueError as error:
            assert str(error) == "not a public key: no point of the curve belongs to it"
            refused.append(int(text[:2], 16))
    # From x^2 = (y^2 - 1) / (d y^2 + 1), worked out with another program
    assert refused[:9] == [2, 7, 8, 11, 12, 13, 17, 20, 22]
    for _ in range(50):
        load_public(public_hex(new_key()))
