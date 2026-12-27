"""Validation and owner enrollment tests for the Central mTLS identity."""
import hashlib
import os
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path

from central_identity import register_central_client_certificate, render_central_identity_panel


def cert(directory, name, role):
    key = directory / (name + "-key.pem")
    out = directory / (name + ".pem")
    args = ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256",
            "-days", "1", "-subj", "/CN=" + name,
            "-addext", "basicConstraints=critical,CA:FALSE",
            "-addext", "keyUsage=critical,digitalSignature,keyEncipherment",
            "-addext", "extendedKeyUsage=" + role,
            "-keyout", str(key), "-out", str(out)]
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    return out.read_text()


class CentralIdentityTest(unittest.TestCase):
    def test_owner_registers_only_public_client_certificate(self):
        with tempfile.TemporaryDirectory(prefix="central-identity-") as folder:
            directory = Path(folder)
            os.chmod(directory, 0o700)
            portal = cert(directory, "portal-client", "clientAuth")
            server = cert(directory, "45c28620-openbao-server", "serverAuth")
            central = cert(directory, "central-de-credenciais", "clientAuth")
            (directory / "portal-ca.pem").write_text(portal)
            (directory / "portal-ca.pem").chmod(0o600)
            (directory / "server.pem").write_text(server)
            (directory / "server.pem").chmod(0o600)
            first = register_central_client_certificate(directory, central)
            self.assertEqual(first["state"], "trusted")
            self.assertEqual((directory / "central-client.pem").read_text(), central)
            self.assertEqual((directory / "central-client.pem").stat().st_mode & 0o777, 0o600)
            second = register_central_client_certificate(directory, central)
            self.assertEqual(second["state"], "already_trusted")
            panel = render_central_identity_panel(directory)
            central_fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(central)).hexdigest()
            self.assertIn("Etapa 1 concluída: Identidade da Central cadastrada e validada", panel)
            self.assertIn(central_fingerprint, panel)
            self.assertIn("Etapa 2 de 2", panel)
            self.assertIn("Configurar conexão mTLS", panel)
            self.assertIn("Verificar conexão mTLS", panel)
            self.assertIn("Certificado público do servidor OpenBao", panel)
            self.assertNotIn("central-identity-form", panel)
            self.assertNotIn("PRIVATE KEY", panel)

    def test_panel_shows_only_the_first_step_before_registration(self):
        with tempfile.TemporaryDirectory(prefix="central-identity-pending-") as folder:
            directory = Path(folder)
            os.chmod(directory, 0o700)
            portal = cert(directory, "portal-client", "clientAuth")
            server = cert(directory, "45c28620-openbao-server", "serverAuth")
            for name, value in (("portal-ca.pem", portal), ("server.pem", server)):
                path = directory / name
                path.write_text(value)
                path.chmod(0o600)
            panel = render_central_identity_panel(directory)
            self.assertIn("Etapa 1 de 2", panel)
            self.assertIn("central-identity-form", panel)
            self.assertIn("Cadastrar e confiar certificado da Central", panel)
            self.assertNotIn("copy-openbao-server-cert", panel)

    def test_rejects_wrong_subject_or_server_auth_certificate(self):
        with tempfile.TemporaryDirectory(prefix="central-identity-") as folder:
            directory = Path(folder)
            os.chmod(directory, 0o700)
            portal = cert(directory, "portal-client", "clientAuth")
            wrong = cert(directory, "not-central", "clientAuth")
            (directory / "portal-ca.pem").write_text(portal)
            (directory / "portal-ca.pem").chmod(0o600)
            with self.assertRaises(ValueError):
                register_central_client_certificate(directory, wrong)
            wrong_suffix = cert(directory, "central-de-credenciais-other", "clientAuth")
            with self.assertRaises(ValueError):
                register_central_client_certificate(directory, wrong_suffix)
            server_auth = cert(directory, "central-de-credenciais", "serverAuth")
            with self.assertRaises(ValueError):
                register_central_client_certificate(directory, server_auth)

    def test_refuses_silent_identity_replacement(self):
        with tempfile.TemporaryDirectory(prefix="central-identity-") as folder:
            directory = Path(folder)
            os.chmod(directory, 0o700)
            portal = cert(directory, "portal-client", "clientAuth")
            central = cert(directory, "central-de-credenciais", "clientAuth")
            replacement = cert(directory, "central-de-credenciais", "clientAuth")
            (directory / "portal-ca.pem").write_text(portal)
            (directory / "portal-ca.pem").chmod(0o600)
            register_central_client_certificate(directory, central)
            with self.assertRaisesRegex(ValueError, "CENTRAL_IDENTITY_ALREADY_REGISTERED"):
                register_central_client_certificate(directory, replacement)


if __name__ == "__main__":
    unittest.main()
