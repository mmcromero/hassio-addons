"""Private local RPC to the separate operator UID.

A UNIX peer's kernel credentials, not HTTP headers or model arguments,
authenticate the gateway process. No generic URL/path/command invocation.
Owner-only methods are reachable from the existing authenticated Ingress
owner controller, never from the MCP tool registry.
"""
import json, socket, socketserver, struct, os, stat
from owner_operations import DecisionError,require

LIMIT=96*1024
METHODS={'listed':1,'propose':4,'status':2,'review':1,'owner_list':0,
    'owner_revision':1,'decide':4,'enable_scope':3,'owner_scopes':0,
    'disable_scope':2,'execute':2,'credential_status':0,'credential_configure':2,'profile_configure':2,'profile_list':0,'network_status':1}

def _recv(sock,n):
    parts=[];remaining=n
    while remaining:
        data=sock.recv(remaining)
        if not data:raise DecisionError('operator_wire_incomplete')
        parts.append(data);remaining-=len(data)
    return b''.join(parts)

def _send(sock,value):
    raw=json.dumps(value,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()
    require(0<len(raw)<=LIMIT,'operator_wire_limit')
    sock.sendall(struct.pack('!I',len(raw))+raw)

def _unique(pairs):
    obj={}
    for k,v in pairs:
        require(k not in obj,'operator_wire_invalid');obj[k]=v
    return obj

def _read(sock):
    n=struct.unpack('!I',_recv(sock,4))[0]
    require(0<n<=LIMIT,'operator_wire_limit')
    return json.loads(_recv(sock,n).decode('utf-8'),object_pairs_hook=_unique)

def _peer(sock):
    return struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i')))[1]

class OperatorServer(socketserver.UnixStreamServer):
    def __init__(self,path,controller,gateway_uid):
        self.controller=controller;self.gateway_uid=gateway_uid
        super().__init__(path,Handler)
        os.chmod(path,0o660)
    def handle_error(self,*_):
        # Suppress all raw errors, including invalid private form data.
        pass

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(60)
        try:
            require(_peer(self.request)==self.server.gateway_uid,'operator_peer_denied')
            msg=_read(self.request)
            require(type(msg) is dict and set(msg)=={'method','args'} and type(msg['method']) is str
                    and msg['method'] in METHODS and type(msg['args']) is list
                    and len(msg['args'])==METHODS[msg['method']],'operator_wire_invalid')
            method=msg['method'];args=msg['args']
            # Every remotely callable method is in the fixed above registry.
            result=getattr(self.server.controller,method)(*args)
            _send(self.request,{'ok':True,'result':result})
        except Exception:
            try:_send(self.request,{'ok':False})
            except Exception:pass

class OperatorClient:
    def __init__(self,path,operator_uid):
        self.path=path;self.uid=operator_uid
    def _call(self,method,*args):
        require(method in METHODS and len(args)==METHODS[method],'operator_wire_invalid')
        try:
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
                s.settimeout(90);s.connect(self.path)
                require(_peer(s)==self.uid,'operator_peer_denied')
                _send(s,{'method':method,'args':list(args)})
                r=_read(s)
                require(type(r) is dict and set(r)=={'ok','result'} and r['ok'] is True,'operator_unavailable')
                return r['result']
        except Exception:raise DecisionError('operator_unavailable') from None
    def listed(self,agent):return self._call('listed',agent)
    def propose(self,agent,kind,name,detail=''):return self._call('propose',agent,kind,name,detail)
    def status(self,agent,rid):return self._call('status',agent,rid)
    def review(self,rid):return self._call('review',rid)
    def owner_list(self):return self._call('owner_list')
    def owner_revision(self,rid):return self._call('owner_revision',rid)
    def decide(self,owner,rid,decision,reviewed_revision):return self._call('decide',owner,rid,decision,reviewed_revision)
    def enable_scope(self,owner,rid,reviewed_revision):return self._call('enable_scope',owner,rid,reviewed_revision)
    def owner_scopes(self):return self._call('owner_scopes')
    def disable_scope(self,owner,sid):return self._call('disable_scope',owner,sid)
    def execute(self,agent,rid):return self._call('execute',agent,rid)
    def credential_status(self):return self._call('credential_status')
    def credential_configure(self,owner,payload):return self._call('credential_configure',owner,payload)
    def profile_configure(self,owner,payload):return self._call('profile_configure',owner,payload)
    def profile_list(self):return self._call('profile_list')
    def network_status(self,agent):return self._call('network_status',agent)
