"""The lab CA, its certificates, and TLS contexts that are strict on both sides.

Copied from Agent-Border-Router tests/unit/test_pki.py, commit 1e014c5. Changed: the name rule of
Section 3.3, and the context for clients without a certificate.
"""

import os
import resource
import ssl
import stat
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from arlp.crypto.keys import write_private
from arlp.crypto.pki import (
    client_context,
    create_ca,
    issue_leaf,
    log_keys,
    peer_name,
    server_context,
)

GW1, GW2 = "gw1.corp.example", "gw2.corp.example"


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pki")
    ca = create_ca(folder / "ca")
    for name in (GW1, GW2):
        issue_leaf(ca, name, folder / name)
    return folder


def files(folder):
    return folder / "cert.pem", folder / "key.pem", folder / "ca.pem"


def contexts(lab, client=GW1, server=GW2, **options):
    return client_context(*files(lab / client), "arlp/1"), server_context(
        *files(lab / server), "arlp/1", **options
    )


def handshake(client, server, hostname=GW2):
    """Both sides of a TLS connection in memory. The server may still refuse after the client."""
    to_client, to_server = ssl.MemoryBIO(), ssl.MemoryBIO()
    one = client.wrap_bio(to_client, to_server, server_hostname=hostname)
    two = server.wrap_bio(to_server, to_client, server_side=True)
    waiting = [one, two]
    while waiting:
        for side in list(waiting):
            try:
                side.do_handshake()
                waiting.remove(side)
            except ssl.SSLWantReadError:
                pass
    return one, two


def custom_leaf(ca, folder, names, *, skip=()):
    """A leaf of the lab CA with any names, in which some extensions can be left out."""
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, GW1)]))
        .issuer_name(ca.certificate.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
    )
    if names:
        alternatives = x509.SubjectAlternativeName(
            [name if isinstance(name, x509.GeneralName) else x509.DNSName(name) for name in names]
        )
        builder = builder.add_extension(alternatives, critical=False)
    if "authority" not in skip:
        builder = builder.add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.key.public_key()),
            critical=False,
        )
    folder.mkdir()
    certificate = builder.sign(ca.key, hashes.SHA256())
    (folder / "cert.pem").write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    write_private(
        folder / "key.pem",
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    (folder / "ca.pem").write_bytes(ca.certificate.public_bytes(serialization.Encoding.PEM))


def test_strict_on_both_sides_and_tls_1_3_and_each_side_knows_the_other(lab):
    client, server = contexts(lab)
    for context in (client, server):
        assert context.verify_flags & ssl.VerifyFlags.VERIFY_X509_STRICT
        assert context.verify_mode is ssl.CERT_REQUIRED
        assert context.minimum_version is ssl.TLSVersion.TLSv1_3
    one, two = handshake(client, server)
    assert one.version() == two.version() == "TLSv1.3"
    assert one.selected_alpn_protocol() == two.selected_alpn_protocol() == "arlp/1"
    assert peer_name(one) == GW2
    assert peer_name(two) == GW1


@pytest.mark.parametrize("client_required", [True, False])
def test_tls_1_2_is_refused(lab, client_required):
    client, server = contexts(lab, client_required=client_required)
    client.minimum_version = ssl.TLSVersion.TLSv1_2
    client.maximum_version = ssl.TLSVersion.TLSv1_2
    with pytest.raises(ssl.SSLError):
        handshake(client, server)


@pytest.mark.parametrize("client_required", [True, False])
def test_a_client_of_another_ca_is_refused_by_the_server(lab, tmp_path, client_required):
    issue_leaf(create_ca(tmp_path / "ca"), GW1, tmp_path / GW1)
    certificate, key, _ = files(tmp_path / GW1)
    client = client_context(certificate, key, lab / GW1 / "ca.pem", "arlp/1")
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(client, contexts(lab, client_required=client_required)[1])


def test_a_server_of_another_ca_is_refused_by_the_client(lab, tmp_path):
    issue_leaf(create_ca(tmp_path / "ca"), GW2, tmp_path / GW2)
    certificate, key, _ = files(tmp_path / GW2)
    server = server_context(certificate, key, lab / GW2 / "ca.pem", "arlp/1")
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(contexts(lab)[0], server)


def test_a_client_without_a_certificate_is_refused_unless_the_server_only_asks_for_one(lab):
    def nameless():
        return ssl.create_default_context(cafile=lab / GW1 / "ca.pem")

    with pytest.raises(ssl.SSLError, match="PEER_DID_NOT_RETURN_A_CERTIFICATE"):
        handshake(nameless(), contexts(lab)[1])
    one, two = handshake(nameless(), contexts(lab, client_required=False)[1])
    assert peer_name(one) == GW2
    assert peer_name(two) is None


def test_a_client_that_shows_its_certificate_is_known_where_it_is_not_required(lab):
    _, two = handshake(*contexts(lab, client_required=False))
    assert peer_name(two) == GW1


def test_the_client_refuses_a_server_with_another_name(lab):
    with pytest.raises(ssl.SSLCertVerificationError, match="Hostname mismatch"):
        handshake(*contexts(lab), hostname="gw3.corp.example")


@pytest.mark.parametrize("side", ["client", "server"])
def test_a_certificate_that_only_strict_checks_refuse_is_refused_on_both_sides(lab, tmp_path, side):
    ca = create_ca(tmp_path / "ca")
    for name in (GW1, GW2):
        custom_leaf(ca, tmp_path / name, [name], skip=("authority",))
        issue_leaf(ca, name, tmp_path / f"good-{name}")
    client = GW1 if side == "client" else f"good-{GW1}"
    server = GW2 if side == "server" else f"good-{GW2}"
    with pytest.raises(ssl.SSLCertVerificationError, match="Missing Authority Key Identifier"):
        handshake(*contexts(tmp_path, client, server))


@pytest.mark.parametrize(
    ("names", "found"),
    [
        (["gw3.corp.example"], "gw3.corp.example"),  # the common name says gw1
        ([], None),
        (["gw1.corp.example", "gw2.corp.example"], None),
        (["*.corp.example"], None),
        (["GW1.corp.example"], None),
        ([x509.UniformResourceIdentifier("gw3.corp.example")], None),  # another kind of name
    ],
)
def test_only_one_dns_name_in_lower_case_identifies_somebody(tmp_path, names, found):
    ca = create_ca(tmp_path / "ca")
    custom_leaf(ca, tmp_path / "odd", names)
    issue_leaf(ca, GW2, tmp_path / GW2)
    one, two = handshake(*contexts(tmp_path, "odd", GW2))
    assert peer_name(one) == GW2
    assert peer_name(two) == found


def test_a_client_does_not_take_the_common_name_of_a_server_for_its_name(tmp_path):
    ca = create_ca(tmp_path / "ca")
    custom_leaf(ca, tmp_path / "nameless", [])  # its common name says gw1
    issue_leaf(ca, GW2, tmp_path / GW2)
    with pytest.raises(ssl.SSLCertVerificationError, match="Hostname mismatch"):
        handshake(*contexts(tmp_path, GW2, "nameless"), hostname=GW1)


@pytest.mark.parametrize("names", [[GW1, GW2], ["*.corp.example"]])
def test_a_server_with_odd_names_is_known_as_nobody(tmp_path, names):
    """TLS alone lets these through, so whoever dials has to ask for peer_name too."""
    ca = create_ca(tmp_path / "ca")
    custom_leaf(ca, tmp_path / "odd", names)
    issue_leaf(ca, GW2, tmp_path / GW2)
    one, _ = handshake(*contexts(tmp_path, GW2, "odd"), hostname=GW1)
    assert peer_name(one) is None


def test_a_key_with_a_password_is_an_error_and_not_a_question(lab, tmp_path):
    certificate, key, ca = files(lab / GW1)
    private = serialization.load_pem_private_key(key.read_bytes(), None)
    locked = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(b"secret"),
    )
    write_private(tmp_path / "key.pem", locked)
    script = (
        "import sys; from pathlib import Path; from arlp.crypto.pki import client_context; "
        "client_context(*map(Path, sys.argv[1:4]), 'arlp/1')"
    )
    # In a terminal of its own, because only there OpenSSL asks
    asked, terminal = os.openpty()
    done = subprocess.run(
        [sys.executable, "-c", script, certificate, tmp_path / "key.pem", ca],
        stdin=terminal,
        stdout=terminal,
        stderr=subprocess.PIPE,
        start_new_session=True,
        timeout=20,
    )
    os.close(terminal)
    os.close(asked)
    assert done.returncode == 1
    assert b"SSLError" in done.stderr


def test_no_certificate_for_something_that_is_not_a_name(tmp_path):
    ca = create_ca(tmp_path / "ca")
    with pytest.raises(ValueError, match="not the name of a node"):
        issue_leaf(ca, "*.corp.example", tmp_path / "odd")
    assert not (tmp_path / "odd").exists()


def test_private_keys_are_only_readable_by_the_owner(lab):
    for path in (lab / "ca" / "key.pem", lab / GW1 / "key.pem"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_new_ca_or_leaf_gets_a_new_folder_and_replaces_nothing(tmp_path):
    ca = create_ca(tmp_path / "run/pki/ca")
    issue_leaf(ca, GW1, tmp_path / "run/lab/gw1/tls")
    before = {path: path.read_bytes() for path in tmp_path.rglob("*.pem")}
    assert len(before) == 5
    with pytest.raises(FileExistsError):
        create_ca(tmp_path / "run/pki/ca")
    with pytest.raises(FileExistsError):
        issue_leaf(ca, GW2, tmp_path / "run/lab/gw1/tls")
    assert {path: path.read_bytes() for path in tmp_path.rglob("*.pem")} == before


@pytest.mark.parametrize("size", [10, 300])  # in the key, and in the certificate behind it
def test_a_full_disk_leaves_no_half_folder_behind(tmp_path, size):
    ca = create_ca(tmp_path / "good")
    before = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, before[1]))
    try:
        with pytest.raises(OSError, match="File too large"):
            create_ca(tmp_path / "ca")
        with pytest.raises(OSError, match="File too large"):
            issue_leaf(ca, GW1, tmp_path / "gw1")
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, before)
    assert [path.name for path in tmp_path.iterdir()] == ["good"]
    issue_leaf(create_ca(tmp_path / "ca"), GW1, tmp_path / "gw1")  # nothing is in the way


def test_the_key_of_the_ca_is_not_next_to_a_leaf(lab):
    assert {path.name for path in (lab / GW1).iterdir()} == {"cert.pem", "key.pem", "ca.pem"}
    assert (lab / GW1 / "key.pem").read_bytes() != (lab / "ca" / "key.pem").read_bytes()


def test_certificates_have_every_extension_and_the_lifetimes_of_section_4_9(lab):
    ca = x509.load_pem_x509_certificate((lab / "ca" / "ca.pem").read_bytes())
    leaf = x509.load_pem_x509_certificate((lab / GW1 / "cert.pem").read_bytes())
    now = datetime.now(UTC)

    def value(kind, certificate=leaf):
        return certificate.extensions.get_extension_for_class(kind).value

    def uses(certificate):
        names = "digital_signature content_commitment key_encipherment data_encipherment"
        names += " key_agreement key_cert_sign crl_sign"  # two more exist only with key_agreement
        return [name for name in names.split() if getattr(value(x509.KeyUsage, certificate), name)]

    assert ca.subject.rfc4514_string() == "CN=Agent-Kill-Switch Lab CA"
    assert value(x509.BasicConstraints, ca) == x509.BasicConstraints(ca=True, path_length=0)
    assert uses(ca) == ["key_cert_sign", "crl_sign"]
    assert value(x509.SubjectKeyIdentifier, ca).digest
    assert ca.not_valid_after_utc - ca.not_valid_before_utc == timedelta(days=30, minutes=5)

    assert not value(x509.BasicConstraints).ca
    assert uses(leaf) == ["digital_signature"]
    assert set(value(x509.ExtendedKeyUsage)) == {
        ExtendedKeyUsageOID.SERVER_AUTH,
        ExtendedKeyUsageOID.CLIENT_AUTH,
    }
    assert value(x509.SubjectAlternativeName).get_values_for_type(x509.DNSName) == [GW1]
    assert (
        value(x509.AuthorityKeyIdentifier).key_identifier
        == value(x509.SubjectKeyIdentifier, ca).digest
    )
    assert leaf.not_valid_after_utc - leaf.not_valid_before_utc == timedelta(days=7, minutes=5)
    assert timedelta(minutes=4) < now - leaf.not_valid_before_utc < timedelta(minutes=6)
    for certificate in (ca, leaf):  # Keycloak has to be able to talk to an issuer
        assert certificate.public_key().curve.name == "secp256r1"
        # Whoever does not understand one of these two must refuse the certificate (RFC 5280)
        assert {extension.oid for extension in certificate.extensions if extension.critical} == {
            x509.BasicConstraints.oid,
            x509.KeyUsage.oid,
        }


def test_an_environment_variable_cannot_switch_on_key_logging(lab, tmp_path, monkeypatch):
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "keys.log"))
    client, server = contexts(lab)
    handshake(client, server)
    assert client.keylog_filename is None
    assert server.keylog_filename is None


@pytest.mark.parametrize("value", [None, "", "0", "yes"])
def test_keys_are_only_logged_in_the_lab(lab, tmp_path, monkeypatch, value):
    monkeypatch.delenv("ARLP_LAB", raising=False)
    if value is not None:
        monkeypatch.setenv("ARLP_LAB", value)
    client, server = contexts(lab)
    with pytest.raises(PermissionError, match="ARLP_LAB=1"):
        log_keys(server, tmp_path / "keys.log")
    handshake(client, server)
    assert list(tmp_path.iterdir()) == []


def test_an_older_file_with_secrets_is_closed_to_others_too(lab, tmp_path, monkeypatch):
    monkeypatch.setenv("ARLP_LAB", "1")
    (tmp_path / "keys.log").touch()
    (tmp_path / "keys.log").chmod(0o644)
    log_keys(contexts(lab)[1], tmp_path / "keys.log")
    assert stat.S_IMODE((tmp_path / "keys.log").stat().st_mode) == 0o600


def test_in_the_lab_the_file_gets_the_secrets_of_every_connection(lab, tmp_path, monkeypatch):
    monkeypatch.setenv("ARLP_LAB", "1")
    client, server = contexts(lab)
    log_keys(server, tmp_path / "keys.log")
    handshake(client, server)
    handshake(client, server)
    assert stat.S_IMODE((tmp_path / "keys.log").stat().st_mode) == 0o600
    log_keys(client, tmp_path / "keys.log")  # a node that starts again adds to the file
    text = (tmp_path / "keys.log").read_text()
    assert text.count("CLIENT_TRAFFIC_SECRET_0 ") == text.count("SERVER_TRAFFIC_SECRET_0 ") == 2
