"""Owner-reviewed Tailscale policy planning: pure, bounded, no API credentials.

The caller must supply an independently approved profile and bind a future
apply to the exact before/after revision. Never call this from a model with a
raw policy or consider this a policy update merely because planning succeeded.
"""
from dataclasses import dataclass, field
import hashlib
import ipaddress
import json
import re

MAX_POLICY = 1024 * 1024
CGNAT = ipaddress.ip_network('100.64.0.0/10')
PROFILE = re.compile(r'[a-z][a-z0-9_-]{0,63}\Z')
CAP = re.compile(r'[a-z0-9][a-z0-9.-]{1,150}/[a-zA-Z0-9/_-]{1,128}\Z')
TOKEN = re.compile(r'"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"|[{}\[\]:,]|true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?')

class PolicyError(ValueError):
    pass

def require(condition, code):
    if not condition: raise PolicyError(code)

def digest(data):
    return hashlib.sha256(data.encode('utf-8')).hexdigest()

def canonical(data):
    return json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)

def unique(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, 'duplicate_policy_key')
        result[k] = v
    return result

def reject_constant(_):
    raise PolicyError('invalid_policy_value')

def tokens(source):
    require(isinstance(source, str) and 0 < len(source.encode('utf-8')) <= MAX_POLICY, 'invalid_policy_size')
    result = []; i = 0
    while i < len(source):
        if source[i] in ' \t\r\n': i += 1; continue
        if source.startswith('//', i):
            end=source.find('\n',i+2); i=len(source) if end < 0 else end+1; continue
        if source.startswith('/*', i):
            end=source.find('*/',i+2); require(end>=0,'unterminated_comment'); i=end+2; continue
        m=TOKEN.match(source,i); require(m is not None,'invalid_policy_syntax')
        result.append((m.group(),i,m.end())); i=m.end()
    return result

def decode(source):
    ts=tokens(source)
    content=' '.join(t[0] for i,t in enumerate(ts) if not (t[0]==',' and i+1<len(ts) and ts[i+1][0] in (']','}')))
    try: obj=json.loads(content,object_pairs_hook=unique,parse_constant=reject_constant)
    except (ValueError,RecursionError): raise PolicyError('invalid_policy_json') from None
    require(isinstance(obj,dict),'invalid_policy_root')
    return obj,ts

def node(ip):
    try: a=ipaddress.ip_address(ip)
    except (ValueError,TypeError): raise PolicyError('invalid_tailnet_node') from None
    require(isinstance(ip,str) and isinstance(a,ipaddress.IPv4Address) and str(a)==ip and a in CGNAT,'invalid_tailnet_node')
    return ip

@dataclass(frozen=True)
class Profile:
    """Loaded only from protected owner registry, not model arguments."""
    name: str
    source: str
    destination: str
    port: int
    capability: str | None = None
    parameters_json: str | None = None
    allow_network: bool = False
    def rule(self):
        require(isinstance(self.name,str) and PROFILE.fullmatch(self.name),'invalid_profile')
        src,dst=node(self.source),node(self.destination)
        require(src!=dst and type(self.port) is int and (self.port==443 or 1024<=self.port<=65535),'invalid_service_port')
        require(type(self.allow_network) is bool,'invalid_network_mode')
        result={'src':[src],'dst':[dst]}
        if self.allow_network: result['ip']=['tcp:'+str(self.port)]
        if self.capability is not None:
            require(isinstance(self.capability,str) and CAP.fullmatch(self.capability) and not self.capability.startswith(('tailscale.com/','tailscale.io/')),'invalid_capability')
            require(isinstance(self.parameters_json,str) and 0<len(self.parameters_json.encode())<=4096,'invalid_capability_parameters')
            try: params=json.loads(self.parameters_json,object_pairs_hook=unique,parse_constant=reject_constant)
            except (ValueError,RecursionError): raise PolicyError('invalid_capability_parameters') from None
            require(isinstance(params,list) and 0<len(params)<=8 and all(isinstance(x,dict) and x for x in params),'invalid_capability_parameters')
            # Owner-reviewed parameters, never credentials or wildcard entries.
            def check(x,depth=0):
                require(depth<=8,'invalid_capability_parameters')
                if isinstance(x,dict):
                    for k,v in x.items():
                        require(re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]{0,63}',k) and not re.search(r'key|secret|password|token|credential',k,re.I),'invalid_capability_parameters'); check(v,depth+1)
                elif isinstance(x,list):
                    require(len(x)<=32,'invalid_capability_parameters')
                    for v in x: check(v,depth+1)
                elif isinstance(x,str): require(0<len(x)<=128 and re.fullmatch(r'[a-zA-Z0-9_.:/-]+',x),'invalid_capability_parameters')
                else: require(type(x) in (bool,int),'invalid_capability_parameters')
            check(params); result['app']={self.capability:params}
        else: require(self.parameters_json is None,'invalid_capability_parameters')
        require('ip' in result or 'app' in result,'empty_profile')
        return result
    def revision(self):
        return digest(canonical({'name':self.name,'port':self.port,'rule':self.rule()}))

@dataclass(frozen=True)
class Plan:
    profile: str
    profile_revision: str
    before_revision: str
    after_revision: str
    etag: str
    operation: str
    changed: bool
    # Not a model-visible policy: repr omission avoids accidental log dumps.
    policy: str = field(repr=False)
    def receipt(self):
        return {k:getattr(self,k) for k in ('profile','profile_revision','before_revision','after_revision','etag','operation','changed')}

def _closing(ts, opening):
    stack=[]
    for i in range(opening,len(ts)):
        t=ts[i][0]
        if t in ('{','['):stack.append(t)
        elif t in ('}',']'):
            require(stack and stack[-1]==('{' if t=='}' else '['),'invalid_policy_nesting');stack.pop()
            if not stack:return i
    raise PolicyError('invalid_policy_nesting')

def _grant_array(ts):
    # Look at top-level members only; nested "grants" strings/comments are inert.
    depth=0
    for i,(t,_,_) in enumerate(ts):
        if t in ('{','['):depth+=1
        elif t in ('}',']'):depth-=1
        elif depth==1 and t.startswith('"') and i+2<len(ts) and ts[i+1][0]==':' and json.loads(t)=='grants':
            require(ts[i+2][0]=='[','invalid_grants'); return i+2
    return None

def add_grant(source, etag, profile):
    """Plan only. Never save/retry automatically. Preserve raw HuJSON bytes."""
    require(isinstance(etag,str) and re.fullmatch(r'"[A-Za-z0-9:._/-]{1,128}"',etag),'missing_or_invalid_etag')
    before,ts=decode(source); rule=profile.rule()
    require('grants' in before or 'acls' in before,'implicit_default_policy_requires_owner_review')
    grants=before.get('grants',[])
    require(isinstance(grants,list) and all(isinstance(x,dict) for x in grants),'invalid_grants')
    if any(canonical(rule)==canonical(x) for x in grants):
        return Plan(profile.name,profile.revision(),digest(source),digest(source),etag,"add",False,source)
    opening=_grant_array(ts)
    if opening is not None:
        closing=_closing(ts,opening)
        previous=ts[closing-1][0]
        insertion=('' if previous in ('[',',') else ',')+'\n    '+json.dumps(rule,ensure_ascii=True,separators=(',', ':'))+'\n  '
        at=ts[closing][1]
    else:
        closing=_closing(ts,0); previous=ts[closing-1][0]
        insertion=('' if previous in ('{',',') else ',')+'\n  "grants": ['+json.dumps(rule,ensure_ascii=True,separators=(',', ':'))+']\n'
        at=ts[closing][1]
    updated=source[:at]+insertion+source[at:]
    expected={**before,'grants':[*grants,rule]}
    actual,_=decode(updated)
    require(canonical(actual)==canonical(expected),'unexpected_policy_delta')
    return Plan(profile.name,profile.revision(),digest(source),digest(updated),etag,"add",True,updated)

def remove_grant(source, etag, profile, prior_receipt):
    """Plan revocation of one exact rule previously inserted by this workflow.

    prior_receipt must come from the trusted persistent owner journal of a
    verified add, not the model or a preview. No effective-denial claim: other
    matching policy rules may still permit access.
    """
    require(isinstance(etag,str) and re.fullmatch(r'"[A-Za-z0-9:._/-]{1,128}"',etag),'missing_or_invalid_etag')
    require(type(prior_receipt) is dict and prior_receipt.get('operation')=='add' and prior_receipt.get('changed') is True and prior_receipt.get('profile')==profile.name and prior_receipt.get('profile_revision')==profile.revision(),'no_owned_grant_receipt')
    before,ts=decode(source); grants=before.get('grants',[]); rule=profile.rule()
    require(isinstance(grants,list) and all(isinstance(x,dict) for x in grants),'invalid_grants')
    matches=[i for i,g in enumerate(grants) if canonical(g)==canonical(rule)]
    if not matches:return Plan(profile.name,profile.revision(),digest(source),digest(source),etag,'remove',False,source)
    require(len(matches)==1,'ambiguous_grant'); idx=matches[0]
    opening=_grant_array(ts); require(opening is not None,'invalid_grants')
    first=opening+1; spans=[]
    while first<len(ts) and ts[first][0]!='[' and ts[first][0]!=']':
        require(ts[first][0]=='{','invalid_grants'); end=_closing(ts,first)
        spans.append((first,end)); first=end+1
        if ts[first][0]==',':first+=1
        else:break
    require(len(spans)==len(grants),'invalid_grant_spans')
    begin,end=spans[idx]; start_offset,stop_offset=ts[begin][1],ts[end][2]
    # Remove only the matched object and one adjacent separator. Preserve any
    # comments and whitespace outside the object, including between tokens.
    comma=end+1 if ts[end+1][0]==',' else begin-1 if ts[begin-1][0]==',' else None
    pieces=[(start_offset,stop_offset)]
    if comma is not None:pieces.append((ts[comma][1],ts[comma][2]))
    updated=source
    for a,b in sorted(pieces,reverse=True):updated=updated[:a]+updated[b:]
    actual,_=decode(updated); expected={**before,'grants':grants[:idx]+grants[idx+1:]}
    require(canonical(actual)==canonical(expected),'unexpected_policy_delta')
    return Plan(profile.name,profile.revision(),digest(source),digest(updated),etag,'remove',True,updated)

def apply_plan(plan, approved_receipt, profile, api, prior_receipt=None):
    """Adapter contract. Owner approval is external; no credentials or API built here.

    api.get() -> (raw HuJSON, ETag); validate(raw) -> True only on native pass;
    compare_and_set(raw, etag) -> True only on exact native accepted write.
    Caller must consume a trusted one-use owner receipt before entering this
    method. Fail closed on uncertain response; never retry or auto rollback.
    """
    require(isinstance(plan,Plan) and type(approved_receipt) is dict and approved_receipt==plan.receipt(),'approval_mismatch')
    require(profile.revision()==plan.profile_revision,'profile_changed')
    raw,etag=api.get()
    require(etag==plan.etag and digest(raw)==plan.before_revision,'policy_changed')
    require(plan.operation in ("add","remove"),"invalid_operation")
    reconstructed=add_grant(raw,etag,profile) if plan.operation=="add" else remove_grant(raw,etag,profile,prior_receipt)
    require(reconstructed==plan,'plan_changed')
    if not plan.changed:return 'already_present' if plan.operation=='add' else 'already_absent'
    require(api.validate(plan.policy) is True,'native_validation_failed')
    require(api.compare_and_set(plan.policy,plan.etag) is True,'apply_unconfirmed')
    current,_=api.get()
    require(canonical(decode(current)[0])==canonical(decode(plan.policy)[0]),'post_apply_unconfirmed')
    return 'verified'
