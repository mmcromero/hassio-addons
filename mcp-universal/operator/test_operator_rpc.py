import os,socket,tempfile,threading,unittest,io,struct,types
from unittest.mock import Mock
from pathlib import Path
from operator_rpc import OperatorServer,OperatorClient,_read,_send,Handler,LIMIT
from owner_operations import DecisionError

class Fixture:
    def listed(self,agent):return [{'agent':agent}]
    def credential_configure(self,owner,payload):return {'status':'configured'}
    def credential_status(self):return {'status':'configured'}
    def execute(self,agent,rid):raise RuntimeError('secret fixture not exposed')

class RPCTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=str(Path(self.tmp.name)/'rpc.sock')
        try:self.server=OperatorServer(self.path,Fixture(),os.geteuid())
        except PermissionError:
            self.tmp.cleanup()
            if os.environ.get('FR_REQUIRE_OPERATOR_SOCKET_TESTS')=='1':raise
            self.skipTest('Environment denies Unix sockets; physical gate required')
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.client=OperatorClient(self.path,os.geteuid())
    def tearDown(self):
        self.server.shutdown();self.thread.join();self.server.server_close();self.tmp.cleanup()
    def test_fixed_api_and_failure(self):
        self.assertEqual(self.client.listed('Muse'),[{'agent':'Muse'}])
        self.assertEqual(self.client.credential_configure('a'*32,{'secret':'fixture'}),{'status':'configured'})
        with self.assertRaisesRegex(DecisionError,'operator_unavailable'):self.client.execute('Muse','a'*32)
        with self.assertRaises(DecisionError):self.client._call('__dict__')
    def test_kernel_identity_not_argument(self):
        with self.assertRaises(DecisionError):OperatorClient(self.path,os.geteuid()+1).listed('Dot')
        self.server.gateway_uid=os.geteuid()+1
        with self.assertRaises(DecisionError):self.client.listed('Dot')
    def test_bad_message(self):
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
            s.connect(self.path);_send(s,{'method':'listed','args':['Dot'],'uid':os.geteuid()})
            self.assertEqual(_read(s),{'ok':False})

class ProtocolTests(unittest.TestCase):
    class Socket:
        def __init__(self,raw,uid):
            self.input=io.BytesIO(raw);self.output=bytearray();self.uid=uid
        def recv(self,n):return self.input.read(n)
        def sendall(self,value):self.output.extend(value)
        def settimeout(self,_):pass
        def getsockopt(self,*_):return struct.pack('3i',1,self.uid,1)
    def dispatch(self,msg,uid=None):
        import json
        raw=json.dumps(msg).encode()
        peer=self.Socket(struct.pack('!I',len(raw))+raw,os.geteuid() if uid is None else uid)
        server=types.SimpleNamespace(controller=Fixture(),gateway_uid=os.geteuid())
        Handler(peer,None,server)
        return json.loads(peer.output[4:])
    def test_authenticated_dispatch_and_allowlist(self):
        self.assertEqual(self.dispatch({'method':'listed','args':['Muse']}),{'ok':True,'result':[{'agent':'Muse'}]})
        self.assertEqual(self.dispatch({'method':'listed','args':['Muse']},uid=os.geteuid()+1),{'ok':False})
        self.assertEqual(self.dispatch({'method':'__dict__','args':[]}),{'ok':False})
        self.assertEqual(self.dispatch({'method':'listed','args':['Muse','Dot']}),{'ok':False})
        self.assertEqual(self.dispatch({'method':'execute','args':['Muse','x']}),{'ok':False})

class UIDIsolationTests(unittest.TestCase):
    def test_real_uid_split(self):
        if os.geteuid()!=0:
            if os.environ.get('FR_REQUIRE_OPERATOR_SOCKET_TESTS')=='1':self.fail('Root build gate required for UID test')
            self.skipTest('UID split checked in ARM64 build')
        import subprocess,sys,time,stat
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);root.chmod(0o755)
            private=root/'private';private.mkdir(mode=0o700);os.chown(private,10002,10002)
            secret=private/'fixture';secret.write_text('synthetic-only-fixture');os.chown(secret,10002,10002);secret.chmod(0o600)
            sd=root/'socket';sd.mkdir();os.chown(sd,10002,10001);sd.chmod(0o2750)
            addr=str(sd/'rpc')
            child=subprocess.Popen([sys.executable,'-c',
                'from operator_rpc import OperatorServer; from test_operator_rpc import Fixture; import sys; OperatorServer(sys.argv[1],Fixture(),10001).serve_forever()',addr],
                user=10002,group=10002,extra_groups=[10001],umask=0o077)
            try:
                for _ in range(100):
                    if os.path.exists(addr) or child.poll() is not None:break
                    time.sleep(.02)
                self.assertIsNone(child.poll())
                self.assertTrue(stat.S_ISSOCK(os.stat(addr).st_mode))
                test='''import sys
from pathlib import Path
from operator_rpc import OperatorClient
try:Path(sys.argv[2]).read_bytes()
except PermissionError:pass
else:raise SystemExit(2)
assert OperatorClient(sys.argv[1],10002).listed('Muse')==[{'agent':'Muse'}]
'''
                result=subprocess.run([sys.executable,'-c',test,addr,str(secret)],user=10001,group=10001,extra_groups=[],capture_output=True,timeout=10)
                self.assertEqual(result.returncode,0)
            finally:
                child.terminate();child.wait(timeout=10)
