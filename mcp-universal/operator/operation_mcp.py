"""MCP-facing projection of the optional owner operator. No approval tool."""
import asyncio
from jsonschema import Draft202012Validator

PREFIX='painel.'
ID={'type':'string','pattern':'^[a-f0-9]{32}$'}
def schema(props,required):return {'type':'object','properties':props,'required':required,'additionalProperties':False}
def item(name,description,props,required,read,destructive=False):
    return {'name':PREFIX+name,'description':description,'inputSchema':schema(props,required),'annotations':{'readOnlyHint':read,'destructiveHint':destructive}}
ITEMS=(
    item('listar_perfis','Lista somente perfis de operação autorizados para a identidade atual.',{},[],True),
    item('solicitar_operacao','Prepara a operação exata; reutiliza autorização de perfil vigente do proprietário, se existir. Não cria autorização, nem executa. Para transferência, detalhe: initial/rotate. Para revogação de rede, detalhe: ID da adição verificada.',{'tipo':{'type':'string','enum':['secret_transfer','tailnet_add','tailnet_remove']},'perfil':{'type':'string','pattern':'^[a-z][a-z0-9_-]{0,63}$'},'detalhe':{'type':'string','maxLength':32}},['tipo','perfil'],False),
    item('status_operacao','Consulta estado da sua operação. Não retorna argumentos ou valores de credenciais.',{'solicitacao_id':ID},['solicitacao_id'],True),
    item('executar_operacao','Executa uma vez a operação exata coberta por autorização vigente do proprietário. Não recarrega nem repete automaticamente após incerteza.',{'solicitacao_id':ID},['solicitacao_id'],False,True),
)
NETWORK=item('status_credencial_rede','Confere se a credencial técnica de rede está configurada, sem expor valores.',{},[],True)
NAMES=frozenset(x['name'] for x in (*ITEMS,NETWORK))

def catalog(controller,agent):
    if controller is None:return []
    # Profiles may become unavailable or mode revoked. Retain own status for
    # historical receipts, but only advertise proposal/execution if eligible.
    try:eligible=bool(controller.listed(agent))
    except Exception:eligible=False
    rows=list(ITEMS) if eligible else [ITEMS[0],ITEMS[2]]
    if hasattr(controller,'network_status'):
        try:controller.network_status(agent);rows.append(NETWORK)
        except Exception:pass
    return rows

async def call(controller,agent,name,args):
    if controller is None or name not in NAMES:return {'error':'Operação não provisionada.'}
    try:
        row=next(x for x in (*ITEMS,NETWORK) if x['name']==name)
        Draft202012Validator(row['inputSchema']).validate(args)
        if name=='painel.status_credencial_rede':
            status=await asyncio.to_thread(controller.network_status,agent)
            return {'status':status.get('status','unavailable'),'orientacao':'Marco: Home Assistant > Fábrica de Ideias - MCP Universal > Abrir interface web > Operações administrativas > Credencial técnica Tailscale. Revogação/renovação: Tailscale > Settings > Trust credentials. Nunca envie o segredo no chat.'}
        if name=='painel.listar_perfis':return {'profiles':await asyncio.to_thread(controller.listed,agent)}
        if name=='painel.solicitar_operacao':
            result=await asyncio.to_thread(controller.propose,agent,args['tipo'],args['perfil'],args.get('detalhe',''))
            return {'solicitacao_id':result['request_id'],'status':result['status'],'painel':'Home Assistant > MCP Universal > Operações administrativas.'}
        if name=='painel.status_operacao':return {'status':await asyncio.to_thread(controller.status,agent,args['solicitacao_id'])}
        result=await asyncio.to_thread(controller.execute,agent,args['solicitacao_id'])
        return {'solicitacao_id':result['request_id'],'status':result['status'],**({'outcome':result['outcome']} if result.get('outcome') in ('verified','already_present','already_absent','uncertain') else {})}
    except Exception:return {'error':'Operação indisponível, não aprovada ou alterada. Consulte o estado; não repita automaticamente.'}
