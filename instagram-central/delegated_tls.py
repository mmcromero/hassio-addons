"""Private direct TLS only. No trust in public proxy headers or bearer reuse."""
import hashlib,hmac,json,os,re,ssl,stat,threading,socket
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

ACTORS=frozenset(("Dot","Claude","Muse","Antigravity"))
BRIDGE_HOST="45c28620-editorial-mcp-universal"
CENTRAL_HOST="45c28620-umdoislab-instagram"
BRIDGE_PORT=18765
CENTRAL_PORT=18999
def protected_bytes(path,max_bytes=65536):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        i=os.fstat(f.fileno())
        if not stat.S_ISREG(i.st_mode) or i.st_nlink!=1 or i.st_uid!=0 or i.st_mode&0o077 or not 0<i.st_size<=max_bytes:
            raise ValueError("invalid private file")
        data=f.read(max_bytes+1)
        if len(data)!=i.st_size:raise ValueError("private file changed")
        return data
def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError("duplicate configuration field")
        out[k]=v
    return out
def read_config(root):
    root=Path(root);i=root.lstat()
    if not stat.S_ISDIR(i.st_mode) or i.st_uid!=0 or i.st_mode&0o077:raise ValueError("private config directory")
    obj=json.loads(protected_bytes(root/"config.json",8192),object_pairs_hook=unique)
    if type(obj) is not dict or type(obj.get("client_sha256")) is not str or not re.fullmatch(r"[a-f0-9]{64}",obj["client_sha256"]):
        raise ValueError("invalid service pin")
    return obj
def server_context(root):
    for name in ("server.pem","server.key","client-ca.pem"):protected_bytes(root/name)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.verify_mode=ssl.CERT_REQUIRED
    ctx.load_verify_locations(cafile=str(root/"client-ca.pem"))
    ctx.load_cert_chain(root/"server.pem",root/"server.key")
    return ctx
def client_context(root,pin):
    pem=protected_bytes(root/"upstream-server.pem")
    if not hmac.compare_digest(hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem.decode("ascii"))).hexdigest(),pin):
        raise ValueError("upstream pin mismatch")
    for name in ("upstream-client.pem","upstream-client.key"):protected_bytes(root/name)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.check_hostname=True;ctx.verify_mode=ssl.CERT_REQUIRED
    ctx.load_verify_locations(cadata=pem.decode("ascii"))
    if hasattr(ssl,"VERIFY_X509_PARTIAL_CHAIN"):ctx.verify_flags|=ssl.VERIFY_X509_PARTIAL_CHAIN
    ctx.load_cert_chain(root/"upstream-client.pem",root/"upstream-client.key")
    return ctx

class PrivateServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,handler,context,pin,host):
        self.context=context;self.pin=pin;self.host=host
        self.slots=threading.BoundedSemaphore(4)
        super().__init__(address,handler)
    def get_request(self):
        raw,addr=super().get_request();raw.settimeout(8)
        conn=None
        try:
            conn=self.context.wrap_socket(raw,server_side=True)
            peer=conn.getpeercert(binary_form=True)
            if not peer or not hmac.compare_digest(hashlib.sha256(peer).hexdigest(),self.pin):
                raise OSError("private peer rejected")
            conn.settimeout(30)
            return conn,addr
        except (OSError,ValueError):
            (conn or raw).close()
            raise OSError("private peer rejected") from None
    def process_request(self,request,address):
        if not self.slots.acquire(False):
            self.shutdown_request(request);return
        try:super().process_request(request,address)
        except BaseException:self.slots.release();raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.slots.release()
class PrivateHandler(BaseHTTPRequestHandler):
    def actor(self):
        claims=self.headers.get_all("X-Universal-Actor",[])
        if (len(claims)!=1 or claims[0] not in ACTORS or self.headers.get_all("Host",[])!=[self.server.host]
                or any(self.headers.get_all(k,[]) for k in ("Authorization","X-Editorial-Key","X-API-Key","X-Forwarded-Proto","Transfer-Encoding"))):
            return None
        return claims[0]
    def transport_https(self):
        return isinstance(self.connection,ssl.SSLSocket)
    def respond(self,status,body):
        raw=b"" if body is None else json.dumps(body,ensure_ascii=False).encode("utf-8")
        self.send_response(status);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store")
        self.end_headers();self.wfile.write(raw)
    def do_GET(self):self.respond(405,{"error":"method_not_allowed"})
    def do_DELETE(self):self.respond(405,{"error":"method_not_allowed"})
    def log_message(self,*args):pass

def start(server):
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    return server,thread
def stop(pair):
    if pair:
        server,thread=pair;server.shutdown();server.server_close();thread.join(timeout=5)

