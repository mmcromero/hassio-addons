"""Optional, direct loopback mTLS transport for delegated Memory actors.
No bearer accepted here; original legacy listener is unchanged.
"""
import hashlib, hmac, json, os, re, ssl, stat
from pathlib import Path
from starlette.responses import JSONResponse
from uvicorn.protocols.http.h11_impl import H11Protocol

ACTORS=frozenset(("Dot","Claude","Muse","Antigravity"))
HEADER=b"x-universal-actor"
ROOT=Path("/config/delegated-mtls")
PORTS={False:28789,True:38789}

def protected(path,maximum=65536):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        i=os.fstat(stream.fileno())
        if not stat.S_ISREG(i.st_mode) or i.st_nlink!=1 or i.st_uid!=0 or i.st_mode&0o037 or not 0<i.st_size<=maximum:
            raise ValueError("delegated_file_identity")
        data=stream.read(maximum+1)
        if len(data)!=i.st_size:raise ValueError("delegated_file_changed")
        return data

def existing_actors(vault):
    admitted=set()
    for actor in ACTORS:
        try:fd=vault.directory(["40-Agentes",actor]);os.close(fd);admitted.add(actor)
        except (OSError,ValueError):pass
    return frozenset(admitted)

def configuration(root=ROOT):
    root=Path(root); i=root.lstat()
    if not stat.S_ISDIR(i.st_mode) or i.st_uid!=0 or i.st_mode&0o027:
        raise ValueError("delegated_dir_identity")
    config=json.loads(protected(root/"config.json",1024))
    if type(config) is not dict or set(config)!={"client_sha256"} or not re.fullmatch(r"[a-f0-9]{64}",config.get("client_sha256","")):
        raise ValueError("delegated_configuration")
    for name in ("server.pem","server.key","client-ca.pem"):protected(root/name)
    return config["client_sha256"]

def protocol_for(pin):
    class PeerPinned(H11Protocol):
        def connection_made(self,transport):
            self._delegation_peer=False
            super().connection_made(transport)
            try:
                tls=transport.get_extra_info("ssl_object")
                peer=tls.getpeercert(binary_form=True) if tls is not None else None
                self._delegation_peer=bool(peer and hmac.compare_digest(hashlib.sha256(peer).hexdigest(),pin))
            except Exception:
                self._delegation_peer=False
            if not self._delegation_peer:transport.close()
        def data_received(self,data):
            if self._delegation_peer:super().data_received(data)
    return PeerPinned

class DelegatedAuthentication:
    def __init__(self,app,identities,principal):
        self.app=app
        self.actors=ACTORS & frozenset(identities)
        self.principal=principal
    async def __call__(self,scope,receive,send):
        if scope["type"]=="lifespan":return await self.app(scope,receive,send)
        headers=scope.get("headers",[])
        values=[v for k,v in headers if k.lower()==HEADER]
        # This ASGI app is exposed only via PeerPinned + TLS client-auth.
        if (scope.get("type")!="http" or scope.get("scheme")!="https" or scope.get("path")!="/mcp"
                or len(values)!=1 or any(k.lower() in {b"authorization",b"x-api-key",b"x-editorial-key"} for k,_ in headers)):
            return await JSONResponse({"error":"unauthorized"},status_code=401)(scope,receive,send)
        try:actor=values[0].decode("ascii")
        except UnicodeError:actor=""
        if actor not in self.actors:
            return await JSONResponse({"error":"unauthorized"},status_code=401)(scope,receive,send)
        stamp=self.principal.set(actor)
        try:return await self.app(scope,receive,send)
        finally:self.principal.reset(stamp)

def serve(app,private,root=ROOT):
    import uvicorn
    pin=configuration(root)
    config=uvicorn.Config(app,host="127.0.0.1",port=PORTS[private],
        http=protocol_for(pin),ws="none",proxy_headers=False,access_log=False,
        ssl_certfile=str(root/"server.pem"),ssl_keyfile=str(root/"server.key"),
        ssl_ca_certs=str(root/"client-ca.pem"),ssl_cert_reqs=ssl.CERT_REQUIRED)
    config.load()
    config.ssl.minimum_version=ssl.TLSVersion.TLSv1_2
    uvicorn.Server(config).run()

