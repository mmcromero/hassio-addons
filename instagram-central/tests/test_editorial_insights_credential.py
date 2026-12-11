import io
from email.message import Message
from unittest.mock import Mock, patch
import tempfile
from pathlib import Path
import unittest

import editorial_insights_credential as credential
import oauth_meta


class InsightsCredentialTest(unittest.TestCase):
    def test_encrypted_and_never_overwrites_publication(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            pub, token = "example-publication-token", "example-insights-token"
            oauth_meta.store_token(root, {"access_token": pub})
            credential.save(root, "umdoislab", "123", token, mode="instagram", version="v27.0")
            self.assertEqual(oauth_meta.load_token(root)["access_token"], pub)
            self.assertEqual(credential.load(root, "umdoislab", "123")["access_token"], token)
            self.assertEqual(credential.load(root, "umdoislab", "123")["mode"], "instagram")
            self.assertEqual(credential.load(root, "umdoislab", "123")["version"], "v27.0")
            self.assertIsNone(credential.load(root, "umdoislab", "124"))
            self.assertIsNone(credential.load(root, "another", "123"))
            self.assertNotIn(token.encode(), (root / "insights" / oauth_meta.TOKEN_FILENAME).read_bytes())
            self.assertNotIn(token, credential.render("umdoislab", "safe", saved=True))

    def test_invalid_token_and_ambiguous_post_refused(self):
        with tempfile.TemporaryDirectory() as raw:
            with self.assertRaises(ValueError):
                credential.save(raw, "umdoislab", "123", "test\nsecret to reject", mode="instagram", version="v27.0")
            with self.assertRaises(ValueError):
                credential.save(raw, "umdoislab", "123", "example-insights-token",
                                mode="https://wrong.example", version="v27.0")
            with self.assertRaises(ValueError):
                credential.save(raw, "umdoislab", "123", "example-insights-token",
                                mode="instagram", version="v27.0/other")
        self.assertIsNone(credential.form(b"csrf=1&csrf=2&token=foo"))
        self.assertIsNone(credential.form(b"csrf=1&token=%FF"))
        self.assertEqual(credential.form(b"csrf=1&token=abc%2B2&mode=instagram&version=v27.0"),
                         ("1", "abc+2", "instagram", "v27.0"))

    def test_symlink_storage_rejected(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            folder = root / "other"
            folder.mkdir()
            (root / "insights").symlink_to(folder)
            with self.assertRaises(oauth_meta.OAuthError):
                credential.save(root, "umdoislab", "123", "example-insights-token",
                                mode="facebook", version="v27.0")

    def test_write_route_requires_owner_origin_and_csrf(self):
        body = b"csrf=csrf-test&token=example-insights-token&mode=facebook&version=v27.0"
        handler = Mock()
        handler.request_configuration.return_value = {"instagram_account_id": "123"}
        handler.request_business.return_value = "umdoislab"
        handler.central_origin.return_value = True
        handler.headers = Message()
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.headers["Content-Length"] = str(len(body))
        with tempfile.TemporaryDirectory() as raw:
            credential.handle(handler, raw, lambda *_: False)
            self.assertEqual(handler.respond.call_args.args[0], 403)
            handler.central_origin.return_value = False
            credential.handle(handler, raw, lambda *_: True)
            self.assertEqual(handler.respond.call_args.args[0], 403)
            handler.central_origin.return_value = True
            handler.rfile = io.BytesIO(body)
            with patch.object(credential.panel_login, "admin_csrf_valid", return_value=False):
                credential.handle(handler, raw, lambda *_: True)
            self.assertEqual(handler.respond.call_args.args[0], 403)
            self.assertIsNone(credential.load(raw, "umdoislab", "123"))
            handler.rfile = io.BytesIO(body)
            with patch.object(credential.panel_login, "admin_csrf_valid", return_value=True):
                credential.handle(handler, raw, lambda *_: True)
            handler.send_response.assert_called_once_with(303)
            self.assertNotIn("example-insights-token", repr(handler.send_header.call_args_list))
