"""Regra de apresentação do Pinkman e aviso de pedido humano (26/12/2026)."""
import sqlite3
import unittest

import handoff_prompt
import pinkman_intro_receipt as intro

DAY = 24 * 3600


def accepted(db, conversation="5511999999999@s.whatsapp.net", account="umdoislab", inbound="m1", now=1000.0):
    claim = intro.reserve(db, "whatsapp", account, conversation, inbound, now)
    assert claim and intro.before_send(db, claim, now) and intro.accept(db, claim)
    return claim


class ApresentacaoTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute(intro.SCHEMA)
        self.c = "5511999999999@s.whatsapp.net"

    def test_conversa_ativa_nao_repete(self):
        accepted(self.db)
        self.assertFalse(intro.renew_if_idle(self.db, "whatsapp", "umdoislab", self.c, 2000.0, 2000.0 + DAY - 1))
        self.assertIsNone(intro.reserve(self.db, "whatsapp", "umdoislab", self.c, "m2", 2000.0 + DAY - 1))

    def test_depois_de_24h_apresenta_de_novo(self):
        accepted(self.db)
        self.assertTrue(intro.renew_if_idle(self.db, "whatsapp", "umdoislab", self.c, 2000.0, 2000.0 + DAY))
        self.assertIsNotNone(intro.reserve(self.db, "whatsapp", "umdoislab", self.c, "m2", 2000.0 + DAY))

    def test_sem_historico_apresenta(self):
        accepted(self.db)
        self.assertTrue(intro.renew_if_idle(self.db, "whatsapp", "umdoislab", self.c, None, 5000.0))

    def test_volta_do_humano_apresenta_de_novo(self):
        accepted(self.db)
        self.assertTrue(intro.forget_accepted(self.db, "whatsapp", None, self.c))
        self.assertIsNotNone(intro.reserve(self.db, "whatsapp", "umdoislab", self.c, "m2", 1500.0))

    def test_nao_toca_reserva_em_andamento_nem_outra_conversa(self):
        accepted(self.db, conversation="5511888888888@s.whatsapp.net")
        claim = intro.reserve(self.db, "whatsapp", "umdoislab", self.c, "m9", 1000.0)
        self.assertFalse(intro.forget_accepted(self.db, "whatsapp", None, self.c))
        self.assertTrue(intro.before_send(self.db, claim, 1001.0))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM pinkman_intro_receipts").fetchone()[0], 2)

    def test_datas_das_centrais(self):
        self.assertEqual(intro.epoch("1970-01-02T00:00:00+00:00"), 86400.0)
        self.assertEqual(intro.epoch("1970-01-02T00:00:00Z"), 86400.0)
        self.assertEqual(intro.epoch("1970-01-02T00:00:00.123456+00:00"), 86400.123456)
        self.assertIsNone(intro.epoch("12/26/2026"))
        self.assertIsNone(intro.epoch(None))


class AvisoHumanoTest(unittest.TestCase):
    def test_pedido_do_cliente_pelo_nucleo(self):
        self.assertEqual(handoff_prompt.choose("atendimento", "Nucleo: customer_requested_human",
                                               "Quero falar com alguém da equipe"), handoff_prompt.REQUESTED)

    def test_falha_do_nucleo_mantem_padrao(self):
        for reason in ("dependency_failure", "model_error", "catalog_error", "unsafe_content"):
            self.assertIsNone(handoff_prompt.choose("atendimento", "Nucleo: " + reason, "qualquer coisa"))

    def test_pedido_reconhecido_pelo_adaptador_ou_sim(self):
        self.assertEqual(handoff_prompt.choose("atendimento", "Mensagem recebida: atendimento", "quero um atendente"),
                         handoff_prompt.REQUESTED)
        self.assertEqual(handoff_prompt.choose("outros", "Cliente confirmou atendimento humano", "sim"),
                         handoff_prompt.REQUESTED)

    def test_conversa_vaga_mantem_padrao(self):
        self.assertIsNone(handoff_prompt.choose("outros", "Mensagem recebida: outros", "hmm"))

    def test_instagram_continua_com_sua_mensagem(self):
        self.assertEqual(handoff_prompt.choose("atendimento", "",
            "Vim do Instagram e gostaria de continuar meu atendimento com uma pessoa."),
            "Recebi sua mensagem! O Marco vai te responder assim que possível.")


class VoltaDoHumanoNaCentralTest(unittest.TestCase):
    """Concluir no painel ou pelo MCP (mesma função) faz o Pinkman se apresentar de novo."""
    def setUp(self):
        import test_accounts
        self.fx = test_accounts.MultiAccountTests()
        self.fx.setUp()
        self.addCleanup(self.fx.tearDown)
        self.mod = self.fx.mod
        self.a = self.fx.a

    def test_concluir_esquece_apresentacao_e_assumir_nao(self):
        sender = "5511999999999@s.whatsapp.net"
        with self.mod.connect(self.a) as db:
            stamp = self.mod.now()
            db.execute("""INSERT INTO conversations(sender_id,sender_name,last_message,last_message_id,
                status,updated_at,created_at) VALUES(?,?,?,?,?,?,?)""",
                (sender, "Contato", "oi", "m1", "pending", stamp, stamp))
            db.execute(intro.SCHEMA)
            accepted(db, conversation=sender, account=self.a.instance)
            self.mod.apply_conversation_action(db, sender, "assume")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM pinkman_intro_receipts").fetchone()[0], 1)
            self.mod.apply_conversation_action(db, sender, "resolve")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM pinkman_intro_receipts").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
