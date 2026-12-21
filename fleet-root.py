"""One-time Dawn worker CA setup. Run offline on encrypted storage.
Usage: python3 -I fleet-root.py SHA256_OF_ISSUER_CSR [--check]
Only the files in fleet-public are for transfer to the API host.
"""
import argparse
import getpass
import hashlib
import os
import sys
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as enc
from cryptography.hazmat.primitives.asymmetric import ec

PEM = enc.Encoding.PEM


def subject(cn):
    return x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, cn)])


def certificate(key, public, cn, depth, days, now):
    return (x509.CertificateBuilder()
            .issuer_name(subject("Dawn Fleet Root")).subject_name(subject(cn))
            .serial_number(x509.random_serial_number()).public_key(public)
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=days))
            .add_extension(x509.BasicConstraints(True, depth), critical=True)
            .add_extension(x509.KeyUsage(True, False, False, False, False,
                                         True, True, False, False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                key.public_key()), False)
            .sign(key, hashes.SHA384()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sha256", help="CSR digest from the API host console")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    data = Path("issuer.csr").read_bytes()
    if hashlib.sha256(data).hexdigest() != args.sha256.lower():
        sys.exit("CSR checksum mismatch")
    csr = x509.load_pem_x509_csr(data)
    pub = csr.public_key()
    if (csr.subject != subject("Dawn Worker Issuer") or not csr.is_signature_valid
            or not isinstance(pub, ec.EllipticCurvePublicKey)
            or not isinstance(pub.curve, ec.SECP384R1)):
        sys.exit("Unexpected issuer request")
    print("Verified issuer.csr checksum, signature, subject and P-384 key.")
    if args.check:
        return
    out = Path("fleet-public")
    private = Path("root.key")
    if any(os.path.lexists(f) for f in (out, private, "root.pem", "root.crl", "issuer.pem")):
        sys.exit("Existing CA files detected. Stop and check your backups.")
    if not sys.stdin.isatty():
        sys.exit("Run interactively on the offline machine.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    password = getpass.getpass("New offline root passphrase (at least 16 characters): ")
    if len(password) < 16 or password != getpass.getpass("Confirm: "):
        sys.exit("Passphrase too short or mismatched")
    key = ec.generate_private_key(ec.SECP384R1())
    protected = key.private_bytes(PEM, enc.PrivateFormat.PKCS8,
                                  enc.BestAvailableEncryption(password.encode()))
    now = datetime.now(timezone.utc)
    root = certificate(key, key.public_key(), "Dawn Fleet Root", 1, 3650, now)
    issuer = certificate(key, pub, "Dawn Worker Issuer", 0, 1095, now)
    crl = (x509.CertificateRevocationListBuilder().issuer_name(root.subject)
           .last_update(now - timedelta(minutes=1)).next_update(now + timedelta(days=365))
           .sign(key, hashes.SHA384()))
    out.mkdir(mode=0o700)
    with private.open("xb") as f:
        f.write(protected)
    for filename, obj in (("root.pem", root), ("issuer.pem", issuer), ("root.crl", crl)):
        content = obj.public_bytes(PEM)
        with (out / filename).open("xb") as f:
            f.write(content)
        print(hashlib.sha256(content).hexdigest(), filename)
    print("Keep root.key offline. Transfer only fleet-public. Renew root.crl within a year.")


if __name__ == "__main__":
    main()
