"""MCP contracts for individual editorial workspace credentials."""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request

KEY=re.compile(r"cew1\.[A-Za-z0-9_-]{43}\Z")
PATH="/editorial/api/workspace"
_TEXT={"type":"string"}
_OBJ={"type":"object"}
_INT={"type":"integer","minimum":1}
_OFFSET={"type":"integer","minimum":0}
SPACE={"space":_TEXT}
LIST={**SPACE,"period":{"type":"string","pattern":"^[0-9]{4}-[0-9]{2}$"},"offset":_OFFSET}
CREATE={**SPACE,"title":_TEXT,"content":_OBJ}
UPDATE={**CREATE,"id":_TEXT,"version":_INT}
PIECE={**SPACE,"id":_TEXT}
REV={**PIECE,"revision":_INT}
APPROVE={**REV,"digest":{"type":"string","pattern":"^[a-f0-9]{64}$"}}
_CATALOG=[
    ("consultar_conexao","Verifica a autenticação de trabalho editorial",{},()),
    ("listar_espacos","Lista espaços editoriais autorizados",{},()),
    ("consultar_espaco","Consulta um espaço editorial",SPACE,("space",)),
    ("listar_itens_roadmap","Lista itens do roadmap no espaço; período opcional YYYY-MM",LIST,("space",)),
    ("criar_item_roadmap","Cria um item de roteiro no espaço",CREATE,tuple(CREATE)),
    ("atualizar_item_roadmap","Atualiza o roadmap na versão esperada",UPDATE,tuple(UPDATE)),
    ("listar_campanhas","Lista as campanhas do espaço",LIST,("space",)),
    ("criar_campanha","Cria uma campanha no espaço",CREATE,tuple(CREATE)),
    ("atualizar_campanha","Atualiza a campanha na versão esperada",UPDATE,tuple(UPDATE)),
    ("registrar_decisao","Registra uma decisão do espaço",CREATE,tuple(CREATE)),
    ("listar_decisoes","Lista as decisões do espaço",LIST,("space",)),
    ("consultar_peca","Consulta peça, revisão e aprovação",PIECE,tuple(PIECE)),
    ("submeter_peca","Submete a revisão atual de uma peça",REV,tuple(REV)),
    ("aprovar_peca","Aprova revisão exata se o agente estiver autorizado",APPROVE,tuple(APPROVE)),
    ("publicar_peca","Enfileira a publicação da versão aprovada, somente quando solicitada explicitamente",APPROVE,tuple(APPROVE)),
]
TOOLS=[{"name":name,"description":label,"inputSchema":{"type":"object","properties":properties,
        "required":list(required),"additionalProperties":False}}
       for name,label,properties,required in _CATALOG]
NAMES=frozenset(t["name"] for t in TOOLS)


class WorkspaceRefused(Exception):
    pass


def call(central,token,name,args):
    if not isinstance(token,str) or not KEY.fullmatch(token) or name not in NAMES or not isinstance(args,dict):
        raise WorkspaceRefused("Ferramenta ou argumentos inválidos")
    req=Request(central.origin+PATH,json.dumps({"name":name,"args":args}).encode(),
                {"Authorization":"Bearer "+token,"Content-Type":"application/json"},method="POST")
    try:
        with central.opener.open(req,timeout=18) as res:
            raw=res.read(524289)
        if len(raw)>524288:
            raise WorkspaceRefused("Resposta muito grande; restrinja o período ou use a próxima página")
        reply=json.loads(raw)
        if not isinstance(reply,dict):
            raise WorkspaceRefused("Resposta do workspace inválida")
        return reply
    except HTTPError as exc:
        status=exc.code
        exc.close()
        raise WorkspaceRefused("Workspace recusou a operação (HTTP %d)"%status) from None
    except (URLError,OSError,ValueError):
        raise WorkspaceRefused("Workspace indisponível. Confira o resultado antes de repetir.") from None
