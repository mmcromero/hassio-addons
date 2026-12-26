import sqlite3,unittest
import atendimento_relatorio as ig
T0="2026-12-25T12:00:00+00:00";T1="2026-12-26T11:30:00+00:00";END="2026-12-26T12:10:00+00:00"
class TestIG(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE automation_sends(recipient_id,sender_id,message_id,status,updated_at)")
        self.db.execute("CREATE TABLE handoff_audit(recipient_id,sender_id,old_state,new_state,changed_at,actor)")
        self.db.execute("CREATE TABLE handoff(recipient_id,sender_id,state,updated_at)")
        ig.ensure(self.db)
    def ev(self,rid,sid,mid,**msg):
        return (None,{"recipient":{"id":rid},"sender":{"id":sid},"message":{"mid":mid,**msg}})
    def test_signed_observable_types_and_dedup(self):
        es=[self.ev("a","c","1",text="PRIVATE UNKNOWN"),self.ev("a","c","1",text="PRIVATE CHANGED"),self.ev("a","c","2",attachments=[{"type":"image","payload":{"url":"PRIVATE"}}]),self.ev("b","c","3",text="other account"),self.ev("a","a","4",text="self"),self.ev("a","c","5",text="echo",is_echo=True),self.ev([],"c","6",text="invalid")]
        ig.observe(self.db,es,{"a"},lambda a,s,m:all(isinstance(v,str) and v for v in (a,s,m)),T0)
        ig.record(self.db,"b","c","1","text",T1)
        ig.record(self.db,"a","c","7","text",T1);ig.record(self.db,"a","c","8","other",T1)
        self.db.executemany("INSERT INTO automation_sends VALUES(?,?,?,?,?)",[("a","c","7","sent",T1),("a","c","8","failed",T1),("b","c","1","sent",T1)])
        self.db.executemany("INSERT INTO handoff_audit VALUES(?,?,?,?,?,?)",[("a","c","bot","pending",T1,"bridge"),("a","c","bot","pending",T1,"panel"),("a","d","bot","pending",T1,"bridge"),("b","c","bot","pending",T1,"bridge")])
        self.db.executemany("INSERT INTO handoff VALUES(?,?,?,?)",[("a","c","pending",T1),("a","d","human",T1),("b","c","pending",T1)])
        d=ig.report(self.db,"a","2026-12-26T11:50:00+00:00")
        self.assertEqual((d["recebidas"],d["recebidas_texto"],d["recebidas_outras"]),(4,2,2))
        self.assertEqual((d["auto_respostas_aceitas"],d["encaminhamentos"],d["conversas_encaminhadas"]),(1,2,2))
        self.assertEqual((d["pendentes_atuais"],d["humanas_abertas"]),(1,1))
        self.assertIsNone(d["humano_respostas_confirmadas"]);self.assertNotIn("fila",d)
        self.assertNotIn("PRIVATE",str(self.db.execute("SELECT * FROM atendimento_metric_event").fetchall()))
        self.assertEqual(ig.report(self.db,"a",END,True)["fila_total"],2)
    def test_no_coverage_not_zero(self):
        d=ig.report(self.db,"none",END)
        self.assertEqual(d["cobertura"],"nao_disponivel")
        for k in ("recebidas","encaminhamentos","auto_respostas_aceitas","humano_respostas_confirmadas"):
            self.assertIsNone(d[k])
    def test_read_only(self):
        ig.record(self.db,"a","c","1","text",T1)
        n=self.db.total_changes;ig.report(self.db,"a",END);self.assertEqual(self.db.total_changes,n)


if __name__=="__main__":unittest.main()
