"""Dedicated non-root operator subprocess. No listening TCP endpoint.

Secrets and the journal are private to UID 10002. The Gateway UID 10001
only reaches the allowlisted RPC socket. This worker does not read the
Gateway's upstream credentials or expose a general API proxy.
"""
import json, os, stat, signal, sys, ctypes
from pathlib import Path
from owner_operations import OwnerOperations,require,RID
from operation_registry import read_registry,add_profile
from tailnet_policy import Profile as TailnetProfile
from types import MappingProxyType
from operation_coordinator import Coordinator
from operator_rpc import OperatorServer
from tailnet_oauth import CredentialManager
from manual_access import ManualPolicy,WRITE

GATEWAY_UID=10001
OPERATOR_UID=10002
DIR='/data/operator-private'
SOCKET='/run/mcp-operator/operation.sock'

class Controller(Coordinator):
    def __init__(self,*args,credentials,manual_policy,**kwargs):
        super().__init__(*args,**kwargs)
        self.credentials=credentials;self.manual_policy=manual_policy
    def credential_status(self):return self.credentials.status()
    def credential_configure(self,owner,payload):return self.credentials.configure(owner,payload)
    def profile_configure(self,owner,payload):
        require(type(owner) is str and RID.fullmatch(owner) and type(payload) is dict
                and set(payload)=={'name','source','destination','port','capability','parameters_json','allow_network'},'profile_invalid')
        profile=TailnetProfile(**payload);profile.rule()
        fd=os.open(DIR,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:profiles=add_profile(fd,OPERATOR_UID,profile)
        finally:os.close(fd)
        self.profiles=MappingProxyType({x.name:x for x in profiles})
        return {'status':'configured'}
    def network_status(self,agent):
        require(self.manual_policy.mode(agent,'tailnet')!='bloqueado','network_mode_blocked')
        return self.credentials.status()
    def profile_list(self):
        return [{'name':p.name,'rule':p.rule()} for p in self.profiles.values() if isinstance(p,TailnetProfile)]

def main():
    require(os.geteuid()==OPERATOR_UID and os.getuid()==OPERATOR_UID,'operator_uid_invalid')
    parent=os.getppid()
    require(parent>0 and ctypes.CDLL(None,use_errno=True).prctl(1,signal.SIGTERM,0,0,0)==0 and os.getppid()==parent,'operator_parent_invalid')
    policy=ManualPolicy(json.loads(os.environ['MCP_MANUAL_ACCESS_POLICY']))
    fd=os.open(DIR,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:profiles=read_registry(fd,OPERATOR_UID)
    finally:os.close(fd)
    store=OwnerOperations(DIR)
    credentials=CredentialManager(DIR,OPERATOR_UID)
    def allowed(agent,kind,profile):
        return policy.mode(agent,'tailnet' if kind.startswith('tailnet_') else 'ha')==WRITE
    controller=Controller(store,profiles,allowed=allowed,network_api=credentials,credentials=credentials,manual_policy=policy)
    server=None
    try:
        server=OperatorServer(SOCKET,controller,GATEWAY_UID)
        print('OPERATOR_PRIVATE_SOCKET=READY',flush=True)
        # Socket directory created by startup, setgid to gateway group;
        # this worker never elevates or binds a public network interface.
        server.serve_forever(poll_interval=.2)
    finally:
        if server:server.server_close()
        credentials.close();store.close()

if __name__=='__main__':
    try:main()
    except Exception:raise SystemExit('OPERATOR_PRIVATE_SOCKET=UNAVAILABLE') from None
