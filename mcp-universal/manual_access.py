"""Owner-controlled capability modes from the Supervisor Configuration tab.

The policy is immutable for one gateway process. It never accepts a mode from
an MCP request, credentials, wildcard tool names, or self-service elevation.
"""
from types import MappingProxyType
import re

BLOCKED = "bloqueado"
READ = "leitura"
WRITE = "leitura_escrita"
ADMIN = "administracao"
MODES = frozenset((BLOCKED, READ, WRITE))
AGENTS = ("Dot", "Claude", "Muse", "Antigravity")
AGENT_NAME=re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
LEGACY_SERVICES = ("memoria", "editorial", "forja", "ha", "atlas", "publisher", "ssh", "n8n")
SERVICES = LEGACY_SERVICES + ("kanban","credenciais","midias","wallet","tailnet","atendimento","cloudflare","ssh_raspberry")

# Defaults preserve the exact pre-panel capabilities. A mode is not itself a
# grant: the gateway also checks its configured upstream capability ceilings.
DEFAULTS = {
    "dot": dict(memoria=WRITE, editorial=WRITE, forja=WRITE, ha=WRITE,
                atlas=READ, publisher=WRITE, ssh=WRITE, n8n=READ),
    "claude": dict(memoria=WRITE, editorial=WRITE, forja=WRITE, ha=WRITE,
                   atlas=BLOCKED, publisher=BLOCKED, ssh=BLOCKED, n8n=BLOCKED),
    "muse": dict(memoria=WRITE, editorial=BLOCKED, forja=WRITE, ha=WRITE,
                 atlas=BLOCKED, publisher=BLOCKED, ssh=BLOCKED, n8n=BLOCKED),
    "antigravity": dict(memoria=WRITE, editorial=BLOCKED, forja=WRITE, ha=WRITE,
                        atlas=BLOCKED, publisher=BLOCKED, ssh=BLOCKED, n8n=BLOCKED),
}
for _agent in DEFAULTS:
    DEFAULTS[_agent].update(kanban=BLOCKED,credenciais=BLOCKED,midias=BLOCKED,wallet=BLOCKED,tailnet=BLOCKED,atendimento=BLOCKED,cloudflare=BLOCKED,ssh_raspberry=BLOCKED)
# The panel is a stable owner configuration, independent of the current
# provisioned routes. A selected mode is still intersected with an actual
# credentialed route at runtime. New write availability does not change
# previously saved modes or default read-only n8n.
AVAILABLE = {agent: {service: ((BLOCKED, READ, WRITE, ADMIN) if service in ("ssh","ssh_raspberry") else (BLOCKED, READ, WRITE)) for service in SERVICES}
             for agent in DEFAULTS}

class ManualPolicy:
    def __init__(self, options):
        if type(options) is not dict or not set(DEFAULTS)<=set(options)<=set(DEFAULTS)|{"owner_grants","agent_modes"}:
            raise ValueError("manual_policy_invalid")
        result={}
        for agent in DEFAULTS:
            values=options[agent]
            if type(values) is not dict or not set(LEGACY_SERVICES)<=set(values)<=set(SERVICES):
                raise ValueError("manual_policy_invalid")
            for service,value in values.items():
                if type(value) is not str or value not in AVAILABLE[agent][service]:
                    raise ValueError("manual_policy_invalid")
            result[agent]=MappingProxyType({**{x:BLOCKED for x in SERVICES if x not in values},**values})
        self.modes=MappingProxyType(result)
        extra={}
        rows=options.get("agent_modes",[])
        self.invalid_agent_modes=False
        if type(rows) is not list or len(rows)>200:self.invalid_agent_modes=True
        else:
            for row in rows:
                if not isinstance(row,str) or len(row)>150:
                    self.invalid_agent_modes=True;break
                parts=row.split("|")
                if len(parts)!=3:
                    self.invalid_agent_modes=True;break
                name,service,mode=parts
                if (not AGENT_NAME.fullmatch(name) or name.casefold() in {x.casefold() for x in (*AGENTS,"Todos")}
                    or service not in SERVICES or (mode not in MODES and (service not in ("ssh","ssh_raspberry") or mode!=ADMIN)) or service in extra.get(name,{})):
                    self.invalid_agent_modes=True;break
                extra.setdefault(name,{})[service]=mode
        self.extra=MappingProxyType({} if self.invalid_agent_modes else {k:MappingProxyType(v) for k,v in extra.items()})
        # Only Supervisor-owned configuration can add grants. A malformed
        # row must not take down previously working integrations.
        rows=options.get("owner_grants",[])
        self.invalid_grants=False
        parsed=[]
        if type(rows) is not list or len(rows)>100 or sum(len(x.encode()) if isinstance(x,str) else 0 for x in rows)>8000:
            self.invalid_grants=True
        else:
            for row in rows:
                if not isinstance(row,str) or not 1<=len(row)<=500:
                    self.invalid_grants=True;break
                parts=row.split("|")
                # Existing three-field entries were Dot-specific. Preserve
                # their exact meaning, but new entries declare the identity.
                if len(parts)==3:parts=["Dot",*parts]
                if (len(parts)!=4 or not AGENT_NAME.fullmatch(parts[0]) or
                    parts[1] not in ("atlas","ha_registry","ha_admin","ha_event","ha_app","ssh_admin","cloudflare") or
                    not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,127}",parts[2]) or
                    not parts[3] or any(ord(c)<32 or ord(c)>126 for c in parts[3])):
                    self.invalid_grants=True;break
                parsed.append(tuple(parts))
        if len(parsed)!=len(set(parsed)):self.invalid_grants=True
        self.owner_grants=tuple() if self.invalid_grants else tuple(parsed)

    def grants(self,agent):
        return tuple((kind,tool,target) for who,kind,tool,target in self.owner_grants if who in (agent,"Todos"))

    def ssh_admin(self, agent, service="ssh"):
        # One owner-controlled SSH selector, never a grant inherited from a
        # legacy textual row. The independent host lease is still mandatory.
        return service in ("ssh","ssh_raspberry") and self._selected_mode(agent,service) == ADMIN

    def mode(self, agent, service):
        selected=self._selected_mode(agent,service)
        return WRITE if selected==ADMIN else selected

    def _selected_mode(self, agent, service):
        # Only exact existing identity names; unknown identities fail closed.
        if service not in SERVICES:return BLOCKED
        if agent in AGENTS:return self.modes[agent.lower()][service]
        return self.extra.get(agent,{}).get(service,BLOCKED)
