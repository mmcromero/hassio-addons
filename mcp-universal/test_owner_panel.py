import os, re, tempfile, unittest
from pathlib import Path
import httpx
from owner_panel import OwnerGrants, make_panel, SUPERVISOR_IP

AGENT="Muse"
UID="a"*32
OTHER="b"*32
GRANT=(AGENT,"atlas","awfah-users-set-user-role","d"*64)
DETAIL={"id":17,"role":"editor","comment":"<script>not trusted</script>"}
def valid(agent,kind,tool,target):
    return (agent,kind,tool,target)==GRANT
def admin(uid=UID):
    return {"X-Remote-User-Id":uid,"X-Remote-User-Groups":"system-admin"}

class OwnerPanelTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_only_approval_and_revocation(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d,0o700)
            s=OwnerGrants(d,valid)
            rid,status=s.propose(*GRANT,DETAIL)
            self.assertEqual(status,"pending");self.assertEqual(s.grants(AGENT),())
            self.assertEqual(s.status(AGENT,rid),"pending")
            self.assertEqual(s.status("Dot",rid),"unknown")
            self.assertEqual(s.status(AGENT,"f"*32),"unknown")
            with self.assertRaises(ValueError):s.status(AGENT,"invalid")
            self.assertEqual(s.propose(*GRANT,DETAIL),(rid,"pending"))
            self.assertFalse((Path(d)/"owner-approved.json").exists())
            app=make_panel(s)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=("127.0.0.1",1)),base_url="http://test") as c:
                self.assertEqual((await c.get("/",headers={**admin(),"X-Forwarded-For":SUPERVISOR_IP})).status_code,403)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=(SUPERVISOR_IP,1)),base_url="http://test") as c:
                self.assertEqual((await c.get("/",headers={"X-Remote-User-Id":UID,"X-Remote-User-Groups":"system-users"})).status_code,403)
                self.assertEqual((await c.get("/",headers={"X-Remote-User-Id":UID})).status_code,403)
                page=await c.get("/",headers=admin())
                self.assertEqual(page.status_code,200)
                self.assertIn("&lt;script&gt;not trusted",page.text)
                self.assertNotIn("<script>not trusted",page.text)
                self.assertIn("no-store",page.headers["Cache-Control"])
                tokens=re.findall(r'name="csrf" value="([a-f0-9]{64})"',page.text)
                self.assertEqual(len(tokens),2)
                data={"id":rid,"decision":"approve","csrf":tokens[0]}
                bad=await c.post("/",headers=admin(OTHER),data=data)
                self.assertEqual(bad.status_code,403);self.assertEqual(s.grants(AGENT),())
                fail=await c.post("/",headers=admin(),data={**data,"decision":"decline"})
                self.assertEqual(fail.status_code,403)
                ok=await c.post("/",headers=admin(),data=data)
                self.assertIn("Autorização salva",ok.text)
                self.assertEqual(s.grants(AGENT),(GRANT[1:],))
                self.assertEqual(s.grants("Dot"),())
                self.assertEqual(s.status(AGENT,rid),"approved")
                self.assertEqual(s.status("Dot",rid),"unknown")
                saved=(Path(d)/"owner-approved.json").read_text()
                self.assertNotIn("not trusted",saved);self.assertNotIn("comment",saved)
                self.assertEqual(os.stat(Path(d)/"owner-approved.json").st_mode&0o777,0o600)
                self.assertEqual(OwnerGrants(d,valid).grants(AGENT),(GRANT[1:],))
                self.assertEqual(OwnerGrants(d,valid).status(AGENT,rid),"approved")
                # POST replay cannot duplicate the grant.
                self.assertIn("Não foi possível", (await c.post("/",headers=admin(),data=data)).text)
                page=await c.get("/",headers=admin())
                token=re.findall(r'name="csrf" value="([a-f0-9]{64})"',page.text)[0]
                rev=await c.post("/",headers=admin(),data={"id":rid,"decision":"revoke","csrf":token})
                self.assertIn("Autorização revogada",rev.text)
                self.assertEqual(s.grants(AGENT),())
                self.assertEqual(OwnerGrants(d,valid).grants(AGENT),())
                self.assertEqual(s.status(AGENT,rid),"unknown")

    async def test_unknown_grant_never_created_and_pending_not_persisted(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d,0o700)
            s=OwnerGrants(d,valid)
            with self.assertRaises(PermissionError):s.propose("Dot",*GRANT[1:],DETAIL)
            with self.assertRaises(PermissionError):s.propose(AGENT,"ssh_admin","ssh_execute","forja-01",{})
            rid,_=s.propose(*GRANT,DETAIL)
            self.assertEqual(OwnerGrants(d,valid).view(),({},{}))
            self.assertEqual(OwnerGrants(d,valid).status(AGENT,rid),"unknown")
            s.decide(rid,"decline")
            self.assertEqual(s.view(),({},{}))
            self.assertEqual(s.status(AGENT,rid),"unknown")
