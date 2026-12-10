"""The encrypted link between a sub-node and a centre node: TLS 1.3 with pinned certificates.

Each side has a certificate and a private key and holds the other side's
certificate as a file. A connection is accepted only when the peer proves it has
the key of exactly a certificate held here (:func:`pinned`); no certificate
authority and no host name takes part. Only TLS 1.3 is spoken, and certificates
with an RSA key are refused (:func:`certificates`), so the key agreement always
has forward secrecy and the signatures are elliptic-curve ones.

The standard library does all of this. Making a certificate (:func:`new_certificate`)
needs the optional ``cryptography`` package; a certificate from any other tool
works as well.
"""

from __future__ import annotations

import datetime
import hashlib
import os
import re
import ssl
from typing import Any, List, Optional

from vrsi.security import crypto
from vrsi.security.zerotrust import write_secret

__all__ = ["certificates", "fingerprint", "server_context", "client_context", "pinned", "new_certificate",
           "LinkError", "CERT_DAYS"]

#: How long a certificate made by :func:`new_certificate` is valid.
CERT_DAYS = 1825
_PEM = re.compile(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", re.S)
# DER of the object identifier 1.2.840.113549.1.1.1 (rsaEncryption): the type of an RSA public key.
# Signature algorithms with RSA have other identifiers (1.2.840.113549.1.1.5 and up).
_RSA_KEY = bytes.fromhex("06092a864886f70d010101")


class LinkError(ValueError):
    """A certificate file cannot be used for the link."""


def certificates(path: str) -> List[bytes]:
    """The certificates in the PEM file *path*, each as DER bytes.
    Raises :class:`LinkError` when the file holds none or one of them has an RSA key."""
    with open(path, encoding="ascii", errors="replace") as fh:
        found = [ssl.PEM_cert_to_DER_cert(block) for block in _PEM.findall(fh.read())]
    if not found:
        raise LinkError("%s: no certificate (PEM) found" % path)
    if any(_RSA_KEY in der for der in found):
        raise LinkError("%s: a certificate with an RSA key; use an elliptic-curve key (P-256 or Ed25519)" % path)
    return found


def fingerprint(der: bytes) -> str:
    """SHA-256 of a certificate, as hex: the name by which a pinned certificate is known."""
    return hashlib.sha256(der).hexdigest()


def _context(purpose: Any, cert: str, key: str, peers: List[str]) -> ssl.SSLContext:
    for path in [cert] + peers:  # refuses an RSA key, our own included
        certificates(path)
    ctx = ssl.SSLContext(purpose)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(cert, key)
    for path in peers:
        ctx.load_verify_locations(path)
    return ctx


def server_context(cert: str, key: str, nodes: List[str]) -> ssl.SSLContext:
    """TLS context of a centre node. *nodes* are the PEM files of the certificates of the
    sub-nodes that may send. A client certificate is optional at the TLS level, because
    browsers that open the centre's page have none; a request that needs one checks it
    with :func:`pinned`. A client that shows a certificate not in *nodes* is refused."""
    ctx = _context(ssl.PROTOCOL_TLS_SERVER, cert, key, nodes)
    ctx.verify_mode = ssl.CERT_OPTIONAL
    return ctx


def client_context(cert: str, key: str, center: str) -> ssl.SSLContext:
    """TLS context of a sub-node. *center* is the PEM file of the centre's certificate.
    The host name is not compared: the certificate itself is (:func:`pinned`)."""
    ctx = _context(ssl.PROTOCOL_TLS_CLIENT, cert, key, [center])
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def pinned(sock: Any, allowed: List[bytes]) -> Optional[str]:
    """Fingerprint of the certificate the peer of the TLS socket *sock* proved to hold,
    when it is one of *allowed* (DER, from :func:`certificates`); otherwise ``None``."""
    der = sock.getpeercert(binary_form=True)
    return fingerprint(der) if der and der in allowed else None


def new_certificate(name: str, directory: str) -> List[str]:
    """Make a private key (P-256) and a self-signed certificate with the common name *name*,
    valid for :data:`CERT_DAYS` days. Writes ``<name>.key`` (readable by its owner only) and
    ``<name>.pem`` into *directory*, never over an existing file, and returns both paths."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name):
        raise LinkError("name: letters, digits, '.', '_' and '-', at most 64 characters")
    crypto.require()
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key_path, cert_path = (os.path.join(directory, name + ext) for ext in (".key", ".pem"))
    for path in (key_path, cert_path):
        if os.path.exists(path):
            raise FileExistsError(path)
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=CERT_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(key, hashes.SHA256()))
    os.makedirs(directory, exist_ok=True)
    write_secret(key_path, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption()))
    with open(cert_path, "xb") as fh:
        fh.write(cert.public_bytes(serialization.Encoding.PEM))
    return [key_path, cert_path]
