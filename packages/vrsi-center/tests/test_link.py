"""The link's certificates: elliptic-curve only, pinned by their bytes."""
import os

import pytest

from vrsi.security import crypto
from vrsi_center import link

needs_crypto = pytest.mark.skipif(not crypto.available(), reason="cryptography not installed")


@needs_crypto
def test_new_certificate_and_fingerprint(tmp_path):
    key, cert = link.new_certificate("node-a", str(tmp_path))
    (der,) = link.certificates(cert)
    assert len(link.fingerprint(der)) == 64 and b"node-a" in der
    assert b"PRIVATE KEY" in open(key, "rb").read() and b"PRIVATE KEY" not in open(cert, "rb").read()
    with pytest.raises(FileExistsError):
        link.new_certificate("node-a", str(tmp_path))
    with pytest.raises(link.LinkError):
        link.new_certificate("../x", str(tmp_path))


@needs_crypto
def test_rsa_certificate_is_refused(tmp_path):
    import datetime

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "old")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key())
            .serial_number(1).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    path = str(tmp_path / "rsa.pem")
    with open(path, "wb") as fh:
        fh.write(cert.public_bytes(serialization.Encoding.PEM))
    with pytest.raises(link.LinkError, match="RSA"):
        link.certificates(path)
    ours = link.new_certificate("node-a", str(tmp_path))
    with pytest.raises(link.LinkError, match="RSA"):
        link.client_context(ours[1], ours[0], path)


def test_file_without_certificate(tmp_path):
    path = str(tmp_path / "empty.pem")
    with open(path, "w") as fh:
        fh.write("not a certificate\n")
    with pytest.raises(link.LinkError):
        link.certificates(path)
    assert not os.path.exists(str(tmp_path / "empty.key"))
