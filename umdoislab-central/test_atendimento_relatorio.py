import sqlite3,unittest
import atendimento_relatorio as wa
T0="2026-12-25T12:00:00+00:00";T1="2026-12-26T11:30:00+00:00";END="2026-12-26T12:10:00+00:00"
class TestWA(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE conversations(sender_id,status,choice_state,updated_at)")
        self.db.execute("INSERT INTO conversations VALUES(?,?,?,?)",("12345678901@s.whatsapp.net","pending","idle",T1))
        self.db.execute("INSERT INTO conversations VALUES(?,?,?,?)",("12345678902@s.whatsapp.net","pending","origin_review",T1))
        self.db.execute("INSERT INTO conversations VALUES(?,?,?,?)",("12345678903@s.whatsapp.net","pending","opted_in",T1))
        self.db.execute("INSERT INTO conversations VALUES(?,?,?,?)",("12345678904@s.whatsapp.net","human","idle",T1))
        wa.ensure(self.db,T0)
    def test_dedup_and_separation(self):
        for k,e in [("inbound_text","i1"),("inbound_text","i1"),("inbound_text","i2"),("handoff","i1"),("handoff","i1"),("handoff","i2"),("auto_accepted","a1"),("manual_confirmed","h1"),("manual_confirmed","h1"),("manual_unlinked","req"),("outgoing_uncertain","unknown")]:
            wa.record(self.db,k,"12345678901@s.whatsapp.net",e,T1)
        d=wa.report(self.db,END)
        self.assertEqual((d["recebidas"],d["encaminhamentos"],d["conversas_encaminhadas"]),(2,2,1))
        self.assertEqual((d["auto_respostas_aceitas"],d["humano_respostas_confirmadas"],d["humano_aceitas_sem_id"],d["humano_origem_incerta"]),(1,1,1,1))
        self.assertEqual((d["pendentes_atuais"],d["humanas_abertas"],d["em_revisao_origem"],d["auto_retomado"]),(1,1,1,1))
        self.assertIsNone(d["recebidas_outras"]);self.assertIsNone(d["aguardando_resposta_humana"]);self.assertNotIn("fila",d)
        self.assertEqual(d["cobertura"],"janela_de_coleta")
        self.assertNotIn("12345678901",str(self.db.execute("SELECT * FROM atendimento_metric_event").fetchall()))
        self.assertEqual(wa.report(self.db,END,True,1,2)["fila_total"],4)
        self.assertEqual(len(wa.report(self.db,END,True,1,2)["fila"]),2)
    def test_partial_window_and_old_excluded(self):
        self.db.execute("UPDATE atendimento_metric_state SET started_at=?",(wa.epoch(T1),))
        wa.record(self.db,"inbound_text","s","old",T0)
        wa.record(self.db,"inbound_text","s","new",T1)
        self.assertEqual(wa.report(self.db,END)["cobertura"],"parcial")
        self.assertEqual(wa.report(self.db,END)["recebidas"],1)
    def test_read_no_write(self):
        n=self.db.total_changes;wa.report(self.db,END);self.assertEqual(n,self.db.total_changes)
    def test_retention(self):
        wa.record(self.db,"inbound_text","s","m",T0)
        future="2027-02-01T12:00:00+00:00"
        wa.record(self.db,"inbound_text","s","n",future)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM atendimento_metric_event").fetchone()[0],1)


if __name__=="__main__":unittest.main()
