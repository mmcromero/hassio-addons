"""Passagem Instagram → WhatsApp: reconhecimento antes do menu e confirmação única. Sem rede."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
PREFILL = "Vim do Instagram e gostaria de continuar meu atendimento com uma pessoa."


class InstagramTransitionTextTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("instagram_transition_unit", ROOT / "instagram_transition.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def test_prefill_and_natural_variants(self):
        for text in (PREFILL, PREFILL.upper(), "  vim do insta e quero falar com uma pessoa ",
                     "Oi! Vim pelo Instagram, queria atendimento humano",
                     "Quero continuar meu atendimento com uma pessoa",
                     "vim do direct, pode me passar pra alguém da equipe?",
                     "Vim do Instagram e gostaria de continuar meu atendimento com uma pessoa. Sobre o pedido 123"):
            self.assertTrue(self.mod.matches(text), text)

    def test_not_a_transition(self):
        for text in ("Oi", "Vi no Instagram o dichavador, quanto custa?", "Quanto custa?",
                     "Instagram", "rastrear pedido 123", "", None, 42, "pessoa " * 80):
            self.assertFalse(self.mod.matches(text), text)


class InstagramTransitionCentralTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CENTRAL_DATA_DIR"] = self.tmp.name
        os.environ["CENTRAL_OPTIONS"] = str(Path(self.tmp.name) / "options.json")
        spec = importlib.util.spec_from_file_location("central_instagram_transition", ROOT / "server.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.mod.init()
        self.sender = "5511999999999@s.whatsapp.net"
        Path(os.environ["CENTRAL_OPTIONS"]).write_text(json.dumps({
            "evolution_url": "http://example.invalid:8080",
            "evolution_api_key": "fake-only",
            "evolution_instance": "umdoislab",
            "auto_test_sender": self.sender,
        }))

    def tearDown(self):
        self.tmp.cleanup()

    def event(self, mid, message, sender=None):
        return {"instance": "umdoislab", "senderId": sender or self.sender,
                "messageId": mid, "messageText": message, "senderName": "Simulação",
                "category": "outros", "handoffRequested": False,
                "isClientMessage": True, "isGroup": False}

    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, *_): return b'{}'

    class HandlerStub:
        def respond(self, status, data):
            return status, data

    def send(self, mid, kind="handoff"):
        with patch.object(self.mod.urllib.request, "urlopen", return_value=self.Response()) as request:
            status, answer = self.mod.Handler.send_automated(self.HandlerStub(), {
                "instance": "umdoislab", "senderId": self.sender,
                "messageId": mid, "kind": kind, "text": ""})
        sent = [json.loads(c.args[0].data)["text"] for c in request.call_args_list]
        return status, answer, sent

    def test_new_conversation_goes_straight_to_human_with_single_confirmation(self):
        result = self.mod.process_inbound(self.event("m1", PREFILL))
        self.assertEqual(result["action"], "handoff")
        self.assertEqual(result["state"], "pending")
        with self.mod.connect() as db:
            row = db.execute("SELECT status,subject,summary FROM conversations").fetchone()
        self.assertEqual((row["status"], row["subject"]), ("pending", "atendimento"))
        self.assertIn("Instagram", row["summary"])
        status, answer, sent = self.send("m1")
        self.assertEqual(status, 200, answer)
        self.assertEqual(sent, ["Recebi sua mensagem! O Marco vai te responder assim que possível."])
        # Mesmo pedido de envio de novo: bloqueado, sem segunda mensagem.
        status, _, sent = self.send("m1")
        self.assertEqual((status, sent), (409, []))

    def test_repeated_webhook_is_ignored(self):
        self.assertEqual(self.mod.process_inbound(self.event("m1", PREFILL))["action"], "handoff")
        self.assertEqual(self.mod.process_inbound(self.event("m1", PREFILL))["action"], "ignore")

    def test_existing_finished_conversation_reopens_once(self):
        self.assertEqual(self.mod.process_inbound(self.event("m1", "Quanto custa?"))["action"], "auto")
        with self.mod.connect() as db:
            db.execute("""INSERT INTO conversations(sender_id,sender_name,subject,summary,last_message,
                last_message_id,status,updated_at,created_at,choice_state)
                VALUES(?,?,?,?,?,?,?,?,?,?)""", (self.sender, "x", "s", "s", "old", "m0", "done", "t", "t", "idle"))
        self.assertEqual(self.mod.process_inbound(self.event("m2", PREFILL))["action"], "handoff")
        self.assertEqual(self.send("m2")[2], ["Recebi sua mensagem! O Marco vai te responder assim que possível."])

    def test_already_waiting_for_human_stays_silent(self):
        self.assertEqual(self.mod.process_inbound(self.event("m1", PREFILL))["action"], "handoff")
        self.assertEqual(self.mod.process_inbound(self.event("m2", PREFILL))["action"], "silent")

    def test_other_handoffs_keep_standard_notice(self):
        ev = self.event("m1", "atendente")
        ev["handoffRequested"] = True
        self.assertEqual(self.mod.process_inbound(ev)["action"], "handoff")
        self.assertEqual(self.send("m1")[2], [self.mod.HANDOFF_PROMPT])

    def test_sender_outside_test_policy_is_ignored(self):
        result = self.mod.process_inbound(self.event("m1", PREFILL, sender="5511888888888@s.whatsapp.net"))
        self.assertEqual(result["action"], "ignore")
        with self.mod.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM conversations").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
