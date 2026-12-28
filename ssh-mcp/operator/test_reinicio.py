"""Real processes, real SSH: what the owner chose must still be what is in force."""
import json,signal,sys,threading,time,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from bancada import Bench,DATA
class Restart(unittest.TestCase):
    def setUp(self):self.b=Bench();self.addCleanup(self.b.close);self.b.start()
    def works(self,why=""):
        last=[None]
        def ok():last[0]=self.b.run("printf livre-$((40+2))");return last[0][0] and "livre-42" in last[0][1]
        self.assertTrue(self.b.wait(ok),(why,last,self.b.state()))
    def denied(self):
        ok,text=self.b.run("printf livre-$((40+2))");self.assertFalse(ok);self.assertNotIn("livre-42",text)
        ok,text=self.b.run("id");self.assertTrue(ok,text)
    def on(self,term="indefinido"):
        code,v=self.b.act(acao="ligar",prazo=term,visto=0);self.assertEqual(code,200,v);return v
    def test_indefinite_survives_app_crash_and_forja_restarts(self):
        self.denied();v=self.on();self.assertIsNone(v["ate"]);self.works()
        for how in ("app","crash","app","forja"):
            if how=="forja":
                self.b.forja_down();time.sleep(2.5);now=self.b.state();self.assertEqual((now["estado"],now["pronto"]),("ativo",False));self.b.reboot();self.b.forja_up()
            else:self.b.stop(signal.SIGKILL if how=="crash" else signal.SIGTERM);self.assertTrue(self.b.options()["admin_access_indefinite"]);self.b.start()
            self.assertTrue(self.b.wait(lambda:self.b.state()["pronto"]),how);now=self.b.state()
            self.assertEqual((now["estado"],now["ate"],now["desde"]),("ativo",None,v["desde"]),how);self.works(how)
        # Both at once, the Forja coming back later: a whole-house power cut.
        self.b.stop(signal.SIGKILL);self.b.forja_down();self.b.reboot();self.b.start();self.assertEqual(self.b.state()["estado"],"ativo");self.b.forja_up()
        self.assertTrue(self.b.wait(lambda:self.b.state()["pronto"]));self.assertEqual(self.b.state()["desde"],v["desde"]);self.works()
    def test_restart_with_the_supervisor_silent(self):
        v=self.on();self.works();self.b.silent=True
        for sig in (signal.SIGTERM,signal.SIGKILL):
            self.b.stop(sig);self.b.start();self.assertTrue(self.b.wait(lambda:self.b.state()["pronto"]));self.assertEqual(self.b.state()["desde"],v["desde"]);self.works()
        self.b.silent=False;time.sleep(1);self.works();self.assertEqual(self.b.act(acao="desligar")[1]["estado"],"desligado");self.denied()
        self.b.silent=True;self.b.stop();self.b.start();self.assertEqual(self.b.state()["estado"],"desligado");self.denied()
    def test_dated_keeps_its_end_and_ends(self):
        v=self.on("15");self.b.stop();time.sleep(1.2);self.b.start();self.assertEqual(self.b.state()["ate"],v["ate"]);self.works()
        self.b.stop();p=DATA/"owner-window.json";s=json.loads(p.read_text());s["since"]-=895;s["until"]-=895;p.write_text(json.dumps(s));self.b.start()
        self.assertTrue(self.b.wait(lambda:self.b.state()["estado"]=="desligado"));self.assertEqual(self.b.state()["motivo"],"prazo");self.assertFalse(self.b.options()["admin_access"]);self.assertIsNone(self.b.lease());self.denied()
    def test_off_stays_off_after_restart(self):
        for sig in (signal.SIGTERM,signal.SIGKILL):
            self.on();self.assertEqual(self.b.act(acao="desligar")[1]["estado"],"desligado");self.assertIsNone(self.b.lease())
            self.b.stop(sig);self.b.start();self.assertEqual(self.b.state()["estado"],"desligado");self.denied()
    def test_native_form_without_restart_and_with_it(self):
        self.b.save({**self.b.options(),"admin_access":True,"admin_access_indefinite":True});self.assertTrue(self.b.wait(lambda:self.b.state().get("pronto")));self.works()
        self.b.save({**self.b.options(),"admin_access":False});self.assertTrue(self.b.wait(lambda:self.b.state()["estado"]=="desligado"));self.denied()
    def test_switch_off_cuts_a_running_command(self):
        self.on();self.works();sid=self.b.connect();out=[];t=threading.Thread(target=lambda:out.append(self.call(sid)));t.start();time.sleep(1.5)
        start=time.time();self.b.act(acao="desligar");t.join(10);self.assertFalse(t.is_alive());self.assertLess(time.time()-start,9);self.assertNotIn("terminou",str(out));self.denied()
    def call(self,sid):
        try:return self.b.tool("ssh_execute",{"session_id":sid,"command":"sleep 25; echo terminou"})
        except Exception as e:return repr(e)
    def test_renewal_never_cuts_a_command(self):
        # Every lease is "about to end" here, so it is replaced at each idle second.
        self.b.stop();self.b.fast["renew"]=10**6;self.b.start();self.on();self.works();sid=self.b.connect();seen=set()
        def run(command):return self.b.tool("ssh_execute",{"session_id":sid,"command":command})
        end=time.time()+60
        while len(seen)<5 and time.time()<end:
            ok,text=run("printf segue-$((1+1))");self.assertTrue(ok and "segue-2" in text,text);seen.add(self.b.lease()["lease_id"]);time.sleep(.2)
        self.assertGreater(len(seen),4);out=[]
        t=threading.Thread(target=lambda:out.append(run("sleep 5; echo terminou")));t.start();time.sleep(1);held=self.b.lease()["lease_id"];time.sleep(3)
        self.assertEqual(self.b.lease()["lease_id"],held);t.join();self.assertTrue(out[0][0] and "terminou" in out[0][1],out)
        self.assertTrue(self.b.wait(lambda:self.b.lease() and self.b.lease()["lease_id"]!=held))
if __name__=="__main__":unittest.main()
