import subprocess
import sys
import unittest
import json
from pathlib import Path

import card

ISSUER = "12345"
SERVICE = "wallet@example.iam.gserviceaccount.com"
LOGO = "https://example.org/logo.png"


class PassTests(unittest.TestCase):
    def test_stable_generic_ids_and_no_payment_fields(self):
        cls, obj = card.build_pass(ISSUER)
        self.assertEqual(cls, {"id": "12345.umdoislab_cartao_visita"})
        self.assertEqual(obj["id"], "12345.umdoislab_cartao_visita_publico")
        self.assertEqual(obj["classId"], cls["id"])
        self.assertEqual(obj["genericType"], "GENERIC_OTHER")
        self.assertEqual(obj["state"], "ACTIVE")
        self.assertEqual(obj["cardTitle"]["defaultValue"]["value"], "UmDoisLab")
        self.assertTrue({"smartTapRedemptionValue", "merchantLocations"}.isdisjoint(obj))

    def test_verified_contact_links(self):
        _, obj = card.build_pass(ISSUER)
        self.assertEqual([v["uri"] for v in obj["linksModuleData"]["uris"]],
                         ["https://umdoislab.com.br/", "https://www.instagram.com/umdoislab/",
                          "https://umdoislab.com.br/perguntas-frequentes/"])

    def test_payloads_are_independent(self):
        _, obj = card.build_pass(ISSUER)
        obj["linksModuleData"]["uris"].clear()
        self.assertEqual(len(card.build_pass(ISSUER)[1]["linksModuleData"]["uris"]), 3)

    def test_explicit_logo_and_url_validation(self):
        self.assertEqual(card.build_pass(ISSUER, logo_url=LOGO)[1]["logo"]["sourceUri"]["uri"], LOGO)
        for url in ["http://example.org/logo", "https://bad@example.org/logo", "https://localhost/logo",
                    "https://example.org:99999/logo", "https://example.org/a\nb"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                card.build_pass(ISSUER, logo_url=url)

    def test_issuer_is_digits_only(self):
        for issuer in ["", "12.34", "١٢", "x/123", 123]:
            with self.subTest(issuer=issuer), self.assertRaises(ValueError):
                card.build_pass(issuer)

    def test_default_claims_reference_existing_object_only(self):
        claims = card.build_claims(ISSUER, SERVICE, issued_at=123)
        self.assertEqual(claims, {
            "iss": SERVICE, "aud": "google", "typ": "savetowallet",
            "iat": 123, "origins": ["https://umdoislab.com.br"],
            "payload": {"genericObjects": [{"id": "12345.umdoislab_cartao_visita_publico"}]},
        })

    def test_explicit_create_on_save_contains_resources_but_no_active_location(self):
        cls, obj = card.build_pass(ISSUER, logo_url=LOGO)
        claims = card.build_claims(ISSUER, SERVICE, mode="create_on_save", logo_url=LOGO)
        self.assertEqual(claims["payload"], {"genericClasses": [cls], "genericObjects": [obj]})
        self.assertNotIn("merchantLocations", obj)

    def test_rejects_malformed_claims_input(self):
        for kwargs in [
            {"mode": "publish"}, {"logo_url": LOGO}, {"issued_at": True},
            {"issued_at": 0}, {"origins": "https://example.org"},
            {"origins": ("https://example.org/path",)},
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                card.build_claims(ISSUER, SERVICE, **kwargs)
        with self.assertRaises(ValueError):
            card.build_claims(ISSUER, "someone@example.org")
        self.assertEqual(card.build_claims(ISSUER, SERVICE, origins=())["origins"], [])

    def test_only_explicit_injected_signer_can_format_link(self):
        claims = card.build_claims(ISSUER, SERVICE, issued_at=123)
        captured = []
        def signer(value):
            captured.append(value)
            return b"fixture.header.signature"
        self.assertEqual(card.add_to_wallet_url(claims, signer),
                         "https://pay.google.com/gp/v/save/fixture.header.signature")
        self.assertEqual(captured, [claims])
        for output in ["not-signed", "a.b.", "a.b.c/d", "https://evil.test/a.b.c", None]:
            with self.subTest(output=output), self.assertRaises(ValueError):
                card.add_to_wallet_url(claims, lambda _: output)

    def test_cli_outputs_only_unsigned_claims(self):
        proc = subprocess.run([sys.executable, str(Path(card.__file__)),
                               "--issuer-id", ISSUER, "--service-account", SERVICE],
                              capture_output=True, text=True, check=True)
        self.assertNotIn(card.SAVE_BASE, proc.stdout)
        self.assertEqual(json.loads(proc.stdout)["payload"]["genericObjects"],
                         [{"id": "12345.umdoislab_cartao_visita_publico"}])


if __name__ == "__main__":
    unittest.main()
