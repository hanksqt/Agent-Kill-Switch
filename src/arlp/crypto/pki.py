"""The lab CA, its certificates, and TLS 1.3 contexts (Sections 3.3 and 4.9).

Copied from Agent-Border-Router src/abr/pki.py, commit 1e014c5. Changed: the names, and a server
can ask for a client certificate without requiring one.
"""

from __future__ import annotations

import shutil
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from arlp import in_the_lab
from arlp.crypto.keys import write_private
from arlp.names import check_name

CA_NAME = "Agent-Kill-Switch Lab CA"
CA_LIFETIME = timedelta(days=30)
LEAF_LIFETIME = timedelta(days=7)
BACKDATED = timedelta(minutes=5)  # a clock that jumps when the laptop wakes up does no harm


@dataclass(frozen=True, slots=True)
class Authority:
    key: ec.EllipticCurvePrivateKey
    certificate: x509.Certificate


def create_ca(folder: Path) -> Authority:
    """A new CA in a new folder: key.pem and ca.pem."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, CA_NAME)])
    certificate = (
        _builder(name, name, key, key, CA_LIFETIME)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(_usage(sign_certificates=True), critical=True)
        .sign(key, hashes.SHA256())
    )
    with _new_folder(folder):
        _write_key(folder / "key.pem", key)
        (folder / "ca.pem").write_bytes(certificate.public_bytes(Encoding.PEM))
    return Authority(key, certificate)


def issue_leaf(ca: Authority, name: str, folder: Path) -> None:
    """A certificate for one name in a new folder: cert.pem, key.pem and the CA's ca.pem."""
    check_name(name)
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    certificate = (
        _builder(subject, ca.certificate.subject, key, ca.key, LEAF_LIFETIME)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(_usage(sign_certificates=False), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage(
                [ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH]
            ),
            critical=False,
        )
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .sign(ca.key, hashes.SHA256())
    )
    with _new_folder(folder):
        _write_key(folder / "key.pem", key)
        (folder / "cert.pem").write_bytes(certificate.public_bytes(Encoding.PEM))
        (folder / "ca.pem").write_bytes(ca.certificate.public_bytes(Encoding.PEM))


def server_context(
    certificate: Path, key: Path, ca: Path, alpn: str, *, client_required: bool = True
) -> ssl.SSLContext:
    """For a listener. Refuses every client without a certificate of our CA. If a certificate is
    not required, a client may show none, but never a wrong one."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.verify_mode = ssl.CERT_REQUIRED if client_required else ssl.CERT_OPTIONAL
    return _finish(context, certificate, key, ca, alpn)


def client_context(certificate: Path, key: Path, ca: Path, alpn: str) -> ssl.SSLContext:
    """For outgoing connections. Checks the server's name and shows our own certificate. TLS is
    content with a name among several or with a wildcard, so also compare peer_name."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.hostname_checks_common_name = False
    return _finish(context, certificate, key, ca, alpn)


def log_keys(context: ssl.SSLContext, file: Path) -> None:
    """Lab only: writes the secrets of every connection to a file, so Wireshark can decrypt it."""
    if not in_the_lab():
        raise PermissionError("tls_key_log is a lab switch, it needs ARLP_LAB=1")
    file.touch(mode=0o600)
    file.chmod(0o600)  # an older one may have been open to others
    context.keylog_filename = str(file)


def peer_name(connection: ssl.SSLObject | ssl.SSLSocket) -> str | None:
    """The name of the node on the other side. None if its certificate has no DNS name, more than
    one, or one that no node can have, like a wildcard. The common name does not count."""
    certificate = connection.getpeercert() or {}
    alternatives = cast("tuple[tuple[str, str], ...]", certificate.get("subjectAltName", ()))
    names = [value for kind, value in alternatives if kind == "DNS"]
    try:
        return check_name(names[0]) if len(names) == 1 else None
    except ValueError:
        return None


def _finish(
    context: ssl.SSLContext, certificate: Path, key: Path, ca: Path, alpn: str
) -> ssl.SSLContext:
    # A plain context, because ssl.create_default_context would write TLS keys to a file when the
    # environment has SSLKEYLOGFILE. The strict checks then have to be switched on here.
    context.verify_flags |= ssl.VerifyFlags.VERIFY_X509_STRICT
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.set_alpn_protocols([alpn])
    context.load_verify_locations(ca)
    context.load_cert_chain(certificate, key, password=b"")  # or OpenSSL would ask for one
    return context


def _builder(
    subject: x509.Name,
    issuer: x509.Name,
    key: ec.EllipticCurvePrivateKey,
    issuer_key: ec.EllipticCurvePrivateKey,
    lifetime: timedelta,
) -> x509.CertificateBuilder:
    now = datetime.now(UTC)
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - BACKDATED)
        .not_valid_after(now + lifetime)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),
            critical=False,
        )
    )


def _usage(*, sign_certificates: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=not sign_certificates,
        content_commitment=False,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        key_cert_sign=sign_certificates,
        crl_sign=sign_certificates,
        encipher_only=False,
        decipher_only=False,
    )


@contextmanager
def _new_folder(folder: Path) -> Iterator[None]:
    """Never one that exists. If not all files fit on the disk, it goes away again, or the next try
    would find it in its way."""
    folder.mkdir(parents=True)
    try:
        yield
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def _write_key(path: Path, key: ec.EllipticCurvePrivateKey) -> None:
    write_private(path, key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
