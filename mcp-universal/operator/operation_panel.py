"""Optional HA Ingress owner-only pages; no MCP approval route."""
import hashlib,hmac,html,json,re,secrets
from urllib.parse import parse_qs
from starlette.requests import Request
from starlette.responses import HTMLResponse,PlainTextResponse
from starlette.routing import Route
from owner_panel import admin_identity,HEADERS

RID=re.compile(r'[a-f0-9]{32}\Z')
REV=re.compile(r'[a-f0-9]{64}\Z')
STYLE="body{font:16px system-ui;margin:20px;max-width:960px;color:#eee;background:#101010}article{background:#232323;border:1px solid #414141;border-radius:12px;padding:16px;margin:12px 0;overflow-wrap:anywhere}a{color:#ffd400}button{padding:12px 18px;font:inherit;margin:4px;background:#ffd400;color:#111;border:0;border-radius:8px;font-weight:bold}form{display:inline-block}pre,code{white-space:pre-wrap;overflow-wrap:anywhere}h1,h2{color:#ffd400}"
STATUS={'pending':'Aguardando decisão','approved':'Autorizada para uma execução','consumed':'Execução iniciada','verified':'Confirmada','uncertain':'Resultado incerto; não repetir','declined':'Recusada','revoked':'Revogada'}
KIND={'secret_transfer':'Transferência de credencial de serviço','tailnet_add':'Adicionar regra Tailnet','tailnet_remove':'Revogar regra Tailnet'}

def routes(controller):
    private=secrets.token_bytes(32)
    def csrf(user,rid,decision,revision):
        return hmac.new(private,f'{user}:{rid}:{decision}:{revision}'.encode(),hashlib.sha256).hexdigest()
    def page(title,body):
        return HTMLResponse("<!doctype html><html lang='pt-BR'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>"+html.escape(title)+"</title><style>"+STYLE+"</style><h1>"+html.escape(title)+"</h1>"+body,headers=HEADERS)
    def denied():return PlainTextResponse('Acesso negado',status_code=403,headers=HEADERS)
    def btn(user,rid,decision,revision,label):
        token=csrf(user,rid,decision,revision)
        return f'<form method="post" action="{rid}"><input type="hidden" name="decision" value="{decision}"><input type="hidden" name="revision" value="{revision}"><input type="hidden" name="csrf" value="{token}"><button>{html.escape(label)}</button></form>'
    async def listing(request:Request):
        if not admin_identity(request):return denied()
        try:rows=controller.owner_list();scopes=controller.owner_scopes()
        except Exception:return page('Operações específicas','<p>Operador indisponível. Nenhuma alteração realizada.</p><a href="./">Voltar</a>')
        cards=[]
        for row in rows:
            rid=row['request_id']
            if not RID.fullmatch(rid):continue
            cards.append('<article><h2>'+html.escape(KIND.get(row['kind'],'Operação'))+'</h2><p>'+html.escape(row['agent']+' · '+row['profile']+' · '+STATUS.get(row['status'],'Desconhecido'))+'</p><a href="operacoes/'+rid+'">Revisar operação</a></article>')
        user=admin_identity(request)
        scope_cards=[]
        for row in scopes:
            sid=row['id']
            if not RID.fullmatch(sid):continue
            scope_cards.append('<article><p>'+html.escape(row['agent']+' · '+row['profile']+' · '+KIND.get(row['kind'],'Operação')+' · '+row['detail'])+'</p>'+
                btn(user,'operacoes/escopo/'+sid,'disable_scope',row['revision'],'Desativar autorização do perfil')+'</article>')
        credential_link='<p><a href="operacoes/credencial-tailscale">Credencial técnica Tailscale</a></p>' if hasattr(controller,'credential_status') else ''
        if hasattr(controller,'profile_configure'):credential_link+='<p><a href="operacoes/perfis-rede">Perfis de rede</a></p>'
        return page('Operações administrativas',credential_link+'<p>Autorize uma vez ou mantenha autorizado o perfil exato. A segunda opção evita pedir autorização novamente para tarefas futuras dentro do mesmo escopo. O modo de acesso continua válido e toda execução fica registrada.</p>'+(''.join(cards) or '<p>Nenhuma operação pendente.</p>')+'<h2>Perfis autorizados</h2>'+(''.join(scope_cards) or '<p>Nenhum perfil com autorização contínua.</p>')+'<a href="./">Voltar às permissões</a>')
    def render(user,rid,notice=''):
        try:
            row=controller.review(rid);revision=controller.owner_revision(rid)
        except Exception:return page('Operação indisponível','<a href="../operacoes">Voltar</a>')
        if not REV.fullmatch(revision):return page('Operação indisponível','<a href="../operacoes">Voltar</a>')
        body='<p>'+html.escape(row['agent']+' · '+row['profile']+' · '+STATUS.get(row['status'],'Desconhecido'))+'</p>'
        if notice:body+='<p role="status">'+html.escape(notice)+'</p>'
        if row['current']:
            body+='<h2>Alteração exata</h2><pre>'+html.escape(json.dumps(row['summary'],ensure_ascii=False,indent=2,sort_keys=True))+'</pre>'
        elif row['status'] in ('pending','approved'):body+='<p>O plano mudou ou a origem está indisponível. Não pode ser autorizado com esta revisão.</p>'
        elif row['status']=='uncertain':body+='<p>Não há confirmação da operação. Verifique a origem e planeje uma nova decisão se necessário; não repita.</p>'
        if row['status']=='pending':
            if row['current']:
                body+=btn(user,rid,'approve',revision,'Autorizar uma execução')
                body+=btn(user,rid,'enable_scope',revision,'Autorizar este perfil para tarefas futuras')
            body+=btn(user,rid,'decline',revision,'Recusar')
        elif row['status']=='approved':body+=btn(user,rid,'revoke',revision,'Revogar antes da execução')
        body+='<p><a href="../operacoes">Voltar</a></p>'
        return page(KIND.get(row['kind'],'Revisão'),body)
    async def detail(request:Request):
        user=admin_identity(request)
        if not user:return denied()
        rid=request.path_params.get('rid','')
        if not isinstance(rid,str) or not RID.fullmatch(rid):return denied()
        if request.method=='GET':return render(user,rid)
        if request.headers.get('content-type','').split(';')[0]!='application/x-www-form-urlencoded':return denied()
        raw=b''
        async for chunk in request.stream():
            raw+=chunk
            if len(raw)>4096:return denied()
        try:
            fields=parse_qs(raw.decode('ascii'),strict_parsing=True,keep_blank_values=True,max_num_fields=3)
            if set(fields)!={'decision','revision','csrf'} or any(len(x)!=1 for x in fields.values()):return denied()
            decision,revision,token=(fields[k][0] for k in ('decision','revision','csrf'))
            if decision not in ('approve','decline','revoke','enable_scope') or not REV.fullmatch(revision) or not hmac.compare_digest(token,csrf(user,rid,decision,revision)):return denied()
            if controller.owner_revision(rid)!=revision:return denied()
            if decision=='enable_scope':controller.enable_scope(user,rid,revision)
            else:controller.decide(user,rid,decision,revision)
        except (ValueError,TypeError,UnicodeError,OSError,PermissionError,KeyError):return render(user,rid,'Decisão não aplicada. Confira o estado da operação.')
        return render(user,rid,{'approve':'Autorização salva. Ainda não executada.','decline':'Solicitação recusada.','revoke':'Autorização revogada.','enable_scope':'Perfil autorizado. Não é preciso repetir esta autorização enquanto seu escopo e modo permanecerem válidos.'}[decision])
    async def credential(request:Request):
        user=admin_identity(request)
        if not user or not hasattr(controller,'credential_configure'):return denied()
        def render_credential(notice=''):
            try:status=controller.credential_status().get('status','unavailable')
            except Exception:status='unavailable'
            token=csrf(user,'credential-tailscale','configure','1')
            body='<p>Estado: '+('Configurada' if status=='configured' else 'Não configurada ou indisponível')+'</p>'
            if notice:body+='<p role="status">'+html.escape(notice)+'</p>'
            body+='<p><a href="https://console.tailscale.com/admin/settings/trust-credentials" target="_blank" rel="noopener noreferrer">Credenciais no Tailscale</a>. Use OAuth com política de acesso (Write), atributos de dispositivos (Write obrigatório) e dispositivos (Read obrigatório), nunca acesso total.</p>'
            body+='<form method="post"><input type="hidden" name="csrf" value="'+token+'"><p><label>Identificação da tailnet <input name="tailnet" required maxlength="254" autocomplete="off"></label></p><p><label>Client ID <input name="client_id" required maxlength="128" autocomplete="off"></label></p><p><label>Client secret <input type="password" name="client_secret" required maxlength="2050" autocomplete="new-password"></label></p><button>Validar e salvar</button></form><p>O valor não será exibido novamente. Teste somente leitura; nenhuma regra alterada.</p><a href="../operacoes">Voltar</a>'
            return page('Credencial técnica Tailscale',body)
        if request.method=='GET':return render_credential()
        if request.headers.get('content-type','').split(';')[0]!='application/x-www-form-urlencoded':return denied()
        raw=b''
        async for chunk in request.stream():
            raw+=chunk
            if len(raw)>8192:return denied()
        try:
            fields=parse_qs(raw.decode('utf-8'),strict_parsing=True,keep_blank_values=True,max_num_fields=4)
            if set(fields)!={'csrf','tailnet','client_id','client_secret'} or any(len(x)!=1 for x in fields.values()):return denied()
            if not hmac.compare_digest(fields['csrf'][0],csrf(user,'credential-tailscale','configure','1')):return denied()
            result=controller.credential_configure(user,{k:fields[k][0] for k in ('tailnet','client_id','client_secret')})
            if result!={'status':'configured','read_verified':True}:raise ValueError('unconfirmed')
        except Exception:return render_credential('Não foi possível validar e salvar. A credencial anterior foi preservada quando a validação falhou.')
        return render_credential('Credencial salva e leitura real confirmada. Nenhuma regra foi alterada.')
    async def profiles(request:Request):
        user=admin_identity(request)
        if not user or not hasattr(controller,'profile_configure'):return denied()
        def show(notice=''):
            try:rows=controller.profile_list()
            except Exception:rows=[]
            body=''.join('<article><h2>'+html.escape(x['name'])+'</h2><pre>'+html.escape(json.dumps(x['rule'],ensure_ascii=False,indent=2))+'</pre></article>' for x in rows)
            if notice:body+='<p role="status">'+html.escape(notice)+'</p>'
            token=csrf(user,'profiles-tailnet','configure','1')
            body+='<p>Cadastre um alvo exato revisado. Não aplica regra nem concede permissão a agentes.</p><form method="post"><input type="hidden" name="csrf" value="'+token+'"><p><label>Nome <input required name="name" maxlength="64"></label></p><p><label>IP origem <input required name="source" maxlength="15"></label></p><p><label>IP destino <input required name="destination" maxlength="15"></label></p><p><label>Porta TCP <input type="number" required name="port" min="443" max="65535"></label></p><p><label><input type="checkbox" name="allow_network" value="yes"> Autorizar TCP no perfil</label></p><p><label>Capability opcional <input name="capability" maxlength="280"></label></p><p><label>Parâmetros da capability (JSON) <textarea name="parameters_json" maxlength="4096"></textarea></label></p><button>Salvar perfil</button></form><p>Salvar não aplica rede. O agente solicita a operação dentro do seletor de rede habilitado e do perfil revisado.</p><a href="../operacoes">Voltar</a>'
            return page('Perfis de rede',body)
        if request.method=='GET':return show()
        if request.headers.get('content-type','').split(';')[0]!='application/x-www-form-urlencoded':return denied()
        raw=b''
        async for chunk in request.stream():
            raw+=chunk
            if len(raw)>8192:return denied()
        try:
            fields=parse_qs(raw.decode('utf-8'),strict_parsing=True,keep_blank_values=True,max_num_fields=8)
            mandatory={'csrf','name','source','destination','port','capability','parameters_json'}
            if not mandatory<=set(fields)<=mandatory|{'allow_network'} or any(len(x)!=1 for x in fields.values()):return denied()
            if not hmac.compare_digest(fields['csrf'][0],csrf(user,'profiles-tailnet','configure','1')):return denied()
            data={x:fields[x][0] for x in ('name','source','destination','capability','parameters_json')}
            data.update(port=int(fields['port'][0]),allow_network=fields.get('allow_network')==['yes'])
            if not data['capability']:data['capability']=None
            if not data['parameters_json']:data['parameters_json']=None
            if controller.profile_configure(user,data)!={'status':'configured'}:raise ValueError('unconfirmed')
        except Exception:return show('Perfil inválido, existente ou não confirmado. Nenhuma regra foi alterada.')
        return show('Perfil salvo. Nenhuma regra de rede foi alterada.')
    async def disable(request:Request):
        user=admin_identity(request);sid=request.path_params.get('sid','')
        if not user or not RID.fullmatch(sid) or request.headers.get('content-type','').split(';')[0]!='application/x-www-form-urlencoded':return denied()
        raw=b''
        async for chunk in request.stream():
            raw+=chunk
            if len(raw)>4096:return denied()
        try:
            fields=parse_qs(raw.decode('ascii'),strict_parsing=True,keep_blank_values=True,max_num_fields=3)
            if set(fields)!={'decision','revision','csrf'} or any(len(x)!=1 for x in fields.values()):return denied()
            d,rev,token=(fields[k][0] for k in ('decision','revision','csrf'))
            row=next((x for x in controller.owner_scopes() if x['id']==sid),None)
            if d!='disable_scope' or not row or rev!=row['revision'] or not hmac.compare_digest(token,csrf(user,'operacoes/escopo/'+sid,d,rev)):return denied()
            controller.disable_scope(user,sid)
        except (ValueError,TypeError,UnicodeError,OSError,PermissionError,KeyError):return denied()
        return page('Perfil desativado','<p>Autorizações ainda não usadas foram revogadas.</p><a href="../../operacoes">Voltar</a>')
    return [Route('/operacoes',listing,methods=['GET']),Route('/operacoes/credencial-tailscale',credential,methods=['GET','POST']),Route('/operacoes/perfis-rede',profiles,methods=['GET','POST']),Route('/operacoes/escopo/{sid}',disable,methods=['POST']),Route('/operacoes/{rid}',detail,methods=['GET','POST'])]
