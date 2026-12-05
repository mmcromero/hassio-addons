"""Owner-only enrollment of the Central's public mTLS certificate."""
import hashlib
import html
import os
import ssl
import subprocess
import tempfile
from pathlib import Path

from external_intake import private_read
from owner_recovery import private_dir, save, sync_dir
from provision import check

SUBJECT = "CN=central-de-credenciais"


def _openssl(args):
    return subprocess.run(["openssl", *args], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, timeout=15, check=True).stdout.decode("ascii")


def validate_central_certificate(directory, certificate):
    check(isinstance(certificate, str) and 1 <= len(certificate) <= 8192
          and certificate.count("-----BEGIN CERTIFICATE-----") == 1
          and certificate.count("-----END CERTIFICATE-----") == 1
          and "PRIVATE KEY" not in certificate)
    try:
        der = ssl.PEM_cert_to_DER_cert(certificate)
        check(len(der) <= 6144)
    except Exception:
        raise ValueError("CENTRAL_CERTIFICATE_INVALID") from None
    fd, name = tempfile.mkstemp(prefix=".central-cert-", dir=directory)
    path = Path(name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(certificate)
            stream.flush()
            os.fsync(stream.fileno())
        subject = _openssl(["x509", "-in", str(path), "-noout", "-subject", "-nameopt", "RFC2253"])
        usage = _openssl(["x509", "-in", str(path), "-noout", "-ext", "extendedKeyUsage"])
        basic = _openssl(["x509", "-in", str(path), "-noout", "-ext", "basicConstraints"])
        key_usage = _openssl(["x509", "-in", str(path), "-noout", "-ext", "keyUsage"])
        _openssl(["x509", "-in", str(path), "-checkend", "600", "-noout"])
        verified = _openssl(["verify", "-trusted", str(path), "-check_ss_sig", "-purpose", "sslclient", str(path)])
        check(subject.strip() == "subject=" + SUBJECT and "TLS Web Client Authentication" in usage
              and "CA:FALSE" in basic and "Digital Signature" in key_usage
              and ": OK" in verified)
        return hashlib.sha256(der).hexdigest()
    except Exception:
        raise ValueError("CENTRAL_CERTIFICATE_INVALID") from None
    finally:
        path.unlink(missing_ok=True)


def register_central_client_certificate(directory, certificate):
    directory = Path(directory)
    private_dir(directory)
    fingerprint = validate_central_certificate(directory, certificate)
    portal = hashlib.sha256(ssl.PEM_cert_to_DER_cert(
        private_read(directory / "portal-ca.pem", 8192).decode("ascii"))).hexdigest()
    check(fingerprint != portal)
    target = directory / "central-client.pem"
    if os.path.lexists(target):
        existing = hashlib.sha256(ssl.PEM_cert_to_DER_cert(
            private_read(target, 8192).decode("ascii"))).hexdigest()
        if existing != fingerprint:
            raise ValueError("CENTRAL_IDENTITY_ALREADY_REGISTERED")
        return {"state": "already_trusted", "fingerprint": fingerprint}
    save(target, certificate.encode("ascii"))
    sync_dir(directory)
    return {"state": "trusted", "fingerprint": fingerprint}


def render_central_identity_panel(directory):
    directory = Path(directory)
    certificate = private_read(directory / "server.pem", 8192).decode("ascii")
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(certificate)).hexdigest()
    registered = os.path.lexists(directory / "central-client.pem")
    status = "Identidade da Central já cadastrada" if registered else "Aguardando certificado público da Central"
    return (
        '<section class="central-identity"><h2>Central de Credenciais — identidade mTLS</h2>'
        '<p>' + html.escape(status) + '</p>'
        '<p>Copie o certificado público do servidor abaixo para configurar a Central. '
        'Depois cole aqui o certificado público gerado pela Central. A chave privada nunca sai do outro add-on.</p>'
        '<p>Este cadastro grava somente o certificado público. Pode ser concluído com o cofre selado; não desbloqueia o OpenBao nem autoriza o piloto #21.</p>'
        '<label>Fingerprint SHA-256 do servidor OpenBao <code>' + fingerprint + '</code></label>'
        '<textarea id="openbao-server-certificate" readonly rows="7" aria-label="Certificado público do servidor OpenBao">'
        + html.escape(certificate) + '</textarea>'
        '<button id="copy-openbao-server-cert" type="button">Copiar certificado público do OpenBao</button>'
        '<form id="central-identity-form" autocomplete="off">'
        '<label>Certificado público da Central <textarea name="certificate" rows="7" maxlength="8192" required></textarea></label>'
        '<button type="submit" disabled>Confiar identidade da Central</button></form>'
        '<p>Somente a rota /v1/external-profiles aceitará esta identidade. Grants e consumidores continuam exclusivos do Portal.</p>'
        '</section>'
    )
