"""Comando do proprietário na conversa, sem rede."""
import importlib.util
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import autoatendimento_comando as cmd
from test_outgoing_verification import payload

SENDER = "5511999999999@s.whatsapp.net"
LID = "123456789012345@lid"


def registro(texto, mid="CMD1", from_me=True, lid=False, mensagem=None):
    key = {"id": mid, "remoteJid": LID if lid else SENDER, "fromMe": from_me}
    if lid:
        key["remoteJidAlt"] = SENDER
    return {"id": 1, "key": key, "messageTimestamp": 1795154160,
            "message": mensagem or {"conversation": texto}}


class Resposta:
    def __init__(self, dados=None, status=200):
        self.status, self.dados = status, json.dumps(dados or {}).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limite=-1):
        return self.dados


class InterpretarTests(unittest.TestCase):
    def test_variacoes(self):
        for t in ("desativar autoatendimento", " Desativar  Autoatendimento. ", "DESATIVAR AUTO-ATENDIMENTO",
                  "desativar auto atendimento!"):
            self.assertEqual(cmd.interpretar(t), "desativar", t)
        self.assertEqual(cmd.interpretar("Ativar autoatendimento"), "ativar")

    def test_so_a_mensagem_inteira(self):
        for t in (None, "", 1, "autoatendimento", "não desativar autoatendimento", "reativar autoatendimento",
                  "desativar autoatendimento amanhã", "como desativar autoatendimento?", "desativar" + " " * 80):
            self.assertIsNone(cmd.interpretar(t), t)

    def test_formatos_de_mensagem(self):
        self.assertEqual(cmd.texto_da_mensagem({"message": {"extendedTextMessage": {"text": "a"}}}), "a")
        self.assertEqual(cmd.texto_da_mensagem(
            {"message": {"ephemeralMessage": {"message": {"extendedTextMessage": {"text": "b"}}}}}), "b")
        for r in (None, {}, {"message": None}, {"message": {"imageMessage": {}}}, {"message": {"ephemeralMessage": {}}}):
            self.assertIsNone(cmd.texto_da_mensagem(r))

    def test_nunca_apaga_mensagem_do_cliente(self):
        def proibido(*a, **k):
            raise AssertionError("não deveria chamar a Evolution")
        self.assertFalse(cmd.apagar_mensagem(registro("x", from_me=False), base_url="http://e", instance="i",
                                             api_key="k", opener=proibido))


class CentralTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        opts = os.path.join(self.tmp.name, "options.json")
        with open(opts, "w") as f:
            json.dump({"bridge_secret": "x" * 24, "evolution_url": "http://evolution.invalid",
                       "evolution_instance": "umdoislab", "evolution_api_key": "chave-ficticia"}, f)
        self.env = patch.dict(os.environ, {"CENTRAL_DATA_DIR": self.tmp.name, "CENTRAL_OPTIONS": opts})
        self.env.start()
        spec = importlib.util.spec_from_file_location("central_comando", os.path.join(os.path.dirname(
            os.path.abspath(__file__)), "server.py"))
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.mod.init()
        self.apagadas = []
        with self.mod.connect() as db:
            self.mod.set_policy_mode(db, "all")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def enviar(self, rec, apagar=200, **extra):
        def busca(pedido, timeout):
            campo = json.loads(pedido.data)["where"]["key"]
            lid = rec["key"]["remoteJid"].endswith("@lid")
            return Resposta(payload([rec] if ("remoteJidAlt" in campo) == lid else []))

        def apaga(pedido, timeout):
            self.assertEqual(pedido.get_method(), "DELETE")
            self.assertEqual(pedido.full_url, "http://evolution.invalid/chat/deleteMessageForEveryone/umdoislab")
            # A regra já está gravada quando a mensagem é apagada.
            self.apagadas.append((json.loads(pedido.data), self.politica()["reason"]))
            if apagar is None:
                raise OSError("fora do ar")
            return Resposta(status=apagar)
        ev = {"instance": "umdoislab", "senderId": SENDER, "messageId": rec["key"]["id"],
              "fromMe": True, "isGroup": False, **extra}
        with patch("outgoing_verification.urlopen", side_effect=busca), \
                patch("urllib.request.urlopen", side_effect=apaga):
            return self.mod.observe_outgoing(ev)

    def politica(self):
        with self.mod.connect() as db:
            return self.mod.contact_policy(db, SENDER)

    def cliente(self, mid, texto="Quanto custa?", **extra):
        return self.mod.process_inbound({"instance": "umdoislab", "senderId": SENDER, "messageId": mid,
                                         "isClientMessage": True, "isGroup": False, "messageText": texto, **extra})

    def test_desativar_e_ativar(self):
        r = self.enviar(registro("Desativar autoatendimento", "C1"))
        self.assertEqual((r["command"], r["commandMessageDeleted"]), ("desativar", True))
        self.assertEqual(self.apagadas, [({"id": "C1", "remoteJid": SENDER, "fromMe": True}, "excluded")])
        self.assertEqual(self.cliente("m1")["reason"], "excluded")
        r = self.enviar(registro("ativar autoatendimento", "C2"))
        self.assertEqual(r["command"], "ativar")
        self.assertEqual(self.politica(), {"allowed": True, "reason": "all"})
        self.assertEqual(self.cliente("m2")["action"], "auto")

    def test_lid_apaga_no_chat_real(self):
        self.enviar(registro("desativar autoatendimento", lid=True))
        self.assertEqual(self.apagadas[0][0]["remoteJid"], LID)
        self.assertFalse(self.politica()["allowed"])

    def test_falha_ao_apagar_mantem_regra(self):
        for i, status in enumerate((None, 500)):
            r = self.enviar(registro("desativar autoatendimento", f"F{i}"), apagar=status)
            self.assertFalse(r["commandMessageDeleted"])
            self.assertEqual(self.politica()["reason"], "excluded")

    def test_pendencia_encerrada_e_reentrega_nao_reaplica(self):
        self.assertEqual(self.cliente("m1", handoffRequested=True)["action"], "handoff")
        self.enviar(registro("desativar autoatendimento", "C1"))
        self.assertEqual(self.mod.routing_decision("umdoislab", SENDER)["state"], "done")
        self.enviar(registro("ativar autoatendimento", "C2"))
        self.assertTrue(self.enviar(registro("desativar autoatendimento", "C1"))["duplicate"])
        self.assertTrue(self.politica()["allowed"])
        self.assertEqual(len(self.apagadas), 2)

    def test_mensagem_comum_robo_e_texto_do_webhook_nao_disparam(self):
        self.assertNotIn("command", self.enviar(registro("oi, tudo bem?", "N1"),
                                                messageText="desativar autoatendimento"))
        with self.mod.connect() as db:
            db.execute("INSERT INTO bot_outbound_ids VALUES(?,?,?)", (SENDER, "B1", self.mod.now()))
        self.assertEqual(self.enviar(registro("desativar autoatendimento", "B1"))["classification"], "bot")
        self.assertIsNone(self.enviar(registro("desativar autoatendimento", "X1", from_me=False)))
        self.assertIsNone(self.enviar(registro("desativar autoatendimento", "G1"), isGroup=True))
        self.assertTrue(self.politica()["allowed"])
        self.assertEqual(self.apagadas, [])

    def test_cliente_escrevendo_o_comando_nao_muda_nada(self):
        self.cliente("m1", "desativar autoatendimento")
        self.assertTrue(self.politica()["allowed"])

    def test_so_o_contato_da_conversa(self):
        self.enviar(registro("desativar autoatendimento"))
        with self.mod.connect() as db:
            self.assertEqual([tuple(r) for r in db.execute("SELECT sender_id,category FROM contact_rules")],
                             [(SENDER, "excluded")])


if __name__ == "__main__":
    unittest.main()
