"""Trusted controller for the existing Ingress owner panel and MCP broker.

No public HTTP endpoints. The caller must obtain agent from the authenticated
MCP context and owner from the existing admin Ingress/CSRF context. Profiles
and adapters come only from operator-owned configuration, never MCP arguments.
The registry is intentionally extensible; no installed application list.
"""
from types import MappingProxyType
from owner_operations import DecisionError,require,Binding,RID
from service_transfer import TransferProfile,TransferPlan,binding_for as transfer_binding,transfer
from tailnet_policy import Profile as TailnetProfile
from tailnet_transaction import prepare as tailnet_prepare,binding_for as tailnet_binding,execute as tailnet_execute

class Coordinator:
    def __init__(self,store,profiles,*,allowed,source_adapters=None,recipient_adapters=None,network_api=None):
        require(callable(allowed),'policy_required')
        registry={}
        for profile in profiles:
            require(isinstance(profile,(TransferProfile,TailnetProfile)) and profile.name not in registry,'profile_registry_invalid')
            registry[profile.name]=profile
        self.profiles=MappingProxyType(registry);self.store=store;self.allowed=allowed
        self.source_adapters=MappingProxyType(dict(source_adapters or {}));self.recipient_adapters=MappingProxyType(dict(recipient_adapters or {}));self.api=network_api
    def _profile(self,agent,kind,name):
        profile=self.profiles.get(name)
        require(profile is not None and self.allowed(agent,kind,profile) is True,'profile_unavailable')
        if kind=='secret_transfer':
            require(isinstance(profile,TransferProfile) and profile.source_peer in self.source_adapters and profile.recipient_peer in self.recipient_adapters,'profile_unavailable')
        else:require(kind in ('tailnet_add','tailnet_remove') and isinstance(profile,TailnetProfile) and self.api is not None,'profile_unavailable')
        return profile
    def listed(self,agent):
        result=[]
        for name,p in self.profiles.items():
            for kind in (('secret_transfer',) if isinstance(p,TransferProfile) else ('tailnet_add','tailnet_remove')):
                try:self._profile(agent,kind,name)
                except DecisionError:continue
                result.append({'profile':name,'kind':kind})
        return result
    def _plan(self,agent,kind,name,detail):
        p=self._profile(agent,kind,name)
        if kind=='secret_transfer':
            require(detail in ('initial','rotate'),'mode_invalid')
            recipient=self.recipient_adapters[p.recipient_peer];source=self.source_adapters[p.source_peer]
            require(source.check_profile(p) is True and recipient.check_profile(p) is True,'profile_unavailable')
            plan=TransferPlan(p.revision,recipient.revision(p,detail),detail)
            return p,plan,transfer_binding(agent,p,plan)
        if kind=='tailnet_remove':require(isinstance(detail,str) and RID.fullmatch(detail),'prior_required')
        else:require(detail=='','arguments_invalid')
        prior=detail or None
        plan=tailnet_prepare(p,self.api,kind.removeprefix('tailnet_'),self.store,prior)
        return p,plan,tailnet_binding(agent,plan,prior)
    def propose(self,agent,kind,name,detail=''):
        try:
            p,plan,binding=self._plan(agent,kind,name,detail)
            rid,status=self.store.propose(binding)
            if status=='pending':status=self.store.allow_scoped(rid,binding)
            return {'request_id':rid,'status':status}
        except Exception:raise DecisionError('request_unavailable') from None
    def status(self,agent,rid):return self.store.status(agent,rid)
    def review(self,rid):
        # Owner-only. Explicit typed projection; no hidden policy, values,
        # file paths, adapter URL or provider errors. Reconstruct current plan.
        row=self.store.review(rid);require(row is not None,'request_unknown')
        saved,status=row
        basic={'request_id':rid,'agent':saved.agent,'kind':saved.kind,'profile':saved.profile,'status':status,'current':False}
        if status not in ('pending','approved'):return basic
        try:
            p,plan,fresh=self._plan(saved.agent,saved.kind,saved.profile,saved.detail)
            if fresh!=saved:return basic
            if saved.kind=='secret_transfer':
                summary={'source_service':p.source_peer,'source_reference':p.source_reference,'recipient_service':p.recipient_peer,'recipient_app':p.recipient_app,'recipient_field':p.recipient_field,'mode':plan.mode,'destination_revision':plan.destination_revision}
            else:
                summary={'rule':p.rule(),'operation':plan.operation,'changed':plan.changed,'before_revision':plan.before_revision,'after_revision':plan.after_revision}
                if saved.detail:summary['prior_request']=saved.detail
            return {**basic,'current':True,'summary':summary}
        except Exception:return basic
    def owner_list(self):
        return [{"request_id":rid,"agent":b.agent,"kind":b.kind,"profile":b.profile,"status":status} for rid,b,status in self.store.owner_requests()]
    def decide(self,owner,rid,decision,reviewed_revision=None):
        row=self.store.review(rid);require(row is not None,'request_unknown');saved,status=row
        if decision=='approve':
            # The UI form binds the exact revision reviewed (including agent,
            # kind, profile, operation detail and destination state).
            require(reviewed_revision==saved.digest,'review_changed')
            try:_,_,fresh=self._plan(saved.agent,saved.kind,saved.profile,saved.detail)
            except Exception:raise DecisionError('review_changed') from None
            require(fresh==saved,'review_changed')
        return self.store.decide(rid,owner,decision,saved)
    def enable_scope(self,owner,rid,reviewed_revision):
        row=self.store.review(rid);require(row is not None,'request_unknown');saved,status=row
        require(status=='pending' and reviewed_revision==saved.digest,'review_changed')
        try:_,_,fresh=self._plan(saved.agent,saved.kind,saved.profile,saved.detail)
        except Exception:raise DecisionError('review_changed') from None
        require(fresh==saved,'review_changed')
        self.store.enable_scope(owner,saved)
        return self.store.allow_scoped(rid,saved)
    def owner_scopes(self):return self.store.owner_scopes()
    def disable_scope(self,owner,sid):self.store.disable_scope(owner,sid)
    def owner_revision(self,rid):
        row=self.store.review(rid);require(row is not None,'request_unknown');return row[0].digest
    def execute(self,agent,rid):
        require(self.store.status(agent,rid)=='approved','operation_not_approved')
        row=self.store.review(rid);require(row is not None,'request_unknown');saved,status=row
        try:
            profile,plan,binding=self._plan(agent,saved.kind,saved.profile,saved.detail)
            require(binding==saved,'plan_changed')
            if saved.kind=='secret_transfer':
                return transfer(self.store,rid,agent,profile,plan,self.source_adapters[profile.source_peer],self.recipient_adapters[profile.recipient_peer])
            return tailnet_execute(self.store,rid,agent,profile,plan,self.api,saved.detail or None)
        except Exception:raise DecisionError('operation_unavailable_or_changed') from None
