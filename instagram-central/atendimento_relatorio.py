"""Relatório IG: recepção direta assinada, sem copiar payloads ou textos."""
import hashlib
import hmac
import secrets
from datetime import datetime, timezone, timedelta

BRT=timezone(timedelta(hours=-3))
RETENTION_SECONDS=35*86400

def epoch(value):
    return int(datetime.fromisoformat(value.replace("Z","+00:00")).timestamp())

def ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS atendimento_metric_state (
        recipient_id TEXT PRIMARY KEY, started_at INTEGER NOT NULL, mac_key BLOB NOT NULL,
        last_pruned INTEGER NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS atendimento_metric_event (
        recipient_id TEXT NOT NULL, event_ref BLOB NOT NULL, at INTEGER NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('text','other')),
        PRIMARY KEY(recipient_id,event_ref))""")
    conn.execute("CREATE INDEX IF NOT EXISTS atendimento_metric_window ON atendimento_metric_event(recipient_id,at)")

def record(conn,account,sender,mid,kind,stamp):
    if kind not in ('text','other') or not all(isinstance(v,str) and v for v in (account,sender,mid)):
        raise ValueError("metric_identity")
    ts=epoch(stamp)
    conn.execute("INSERT OR IGNORE INTO atendimento_metric_state VALUES(?,?,?,?)",
                 (account,ts,secrets.token_bytes(32),ts))
    key=conn.execute("SELECT mac_key FROM atendimento_metric_state WHERE recipient_id=?",(account,)).fetchone()[0]
    ref=hmac.new(bytes(key),(sender+"\x00"+mid).encode(),hashlib.sha256).digest()
    conn.execute("INSERT OR IGNORE INTO atendimento_metric_event VALUES(?,?,?,?)",(account,ref,ts,kind))
    if conn.execute("""UPDATE atendimento_metric_state SET last_pruned=? WHERE recipient_id=?
                      AND last_pruned<=?""",(ts,account,ts-86400)).rowcount:
        conn.execute("DELETE FROM atendimento_metric_event WHERE recipient_id=? AND at<?",(account,ts-RETENTION_SECONDS))

def observe(conn,envelopes,allowed,valid_identity,stamp):
    # Só mensagens diretas autenticadas e escopadas. Não lê mídia ou seus URLs,
    # somente a existência do texto para distinguir cobertura da automação.
    for _,event in envelopes:
        if not isinstance(event,dict):continue
        msg=event.get("message");sender=event.get("sender");recipient=event.get("recipient")
        if not all(isinstance(v,dict) for v in (msg,sender,recipient)) or msg.get("is_echo") is True:continue
        rid=recipient.get("id");sid=sender.get("id");mid=msg.get("mid")
        if not isinstance(rid,str) or rid not in allowed or sid==rid or not valid_identity(rid,sid,mid):continue
        text=msg.get("text")
        record(conn,rid,sid,mid,"text" if isinstance(text,str) and text.strip() else "other",stamp)

def report(conn,account,stamp,list_queue=False,page=1,size=25):
    end=epoch(stamp);start=end-86400
    row=conn.execute("SELECT started_at FROM atendimento_metric_state WHERE recipient_id=?",(account,)).fetchone()
    covered=int(row[0]) if row is not None else None
    lo=max(start,covered) if covered is not None else None
    def count(kind):
        if lo is None:return None
        return conn.execute("SELECT COUNT(*) FROM atendimento_metric_event WHERE recipient_id=? AND kind=? AND at>=? AND at<?",
                            (account,kind,lo,end)).fetchone()[0]
    def sent():
        if lo is None:return None
        return conn.execute("""SELECT COUNT(*) FROM automation_sends WHERE recipient_id=? AND status='sent'
            AND unixepoch(updated_at)>=? AND unixepoch(updated_at)<?""",(account,lo,end)).fetchone()[0]
    def handoff(distinct=False):
        if lo is None:return None
        op="COUNT(DISTINCT sender_id)" if distinct else "COUNT(*)"
        return conn.execute(f"""SELECT {op} FROM handoff_audit WHERE recipient_id=? AND actor='bridge'
            AND old_state<>'pending' AND new_state='pending' AND unixepoch(changed_at)>=?
            AND unixepoch(changed_at)<?""",(account,lo,end)).fetchone()[0]
    stats=conn.execute("""SELECT COUNT(*) FILTER(WHERE state='pending'),
       COUNT(*) FILTER(WHERE state='human') FROM handoff WHERE recipient_id=?""",(account,)).fetchone()
    texts,other=count("text"),count("other")
    view={"inicio_janela":datetime.fromtimestamp(start,BRT).isoformat(),
          "fim_janela":datetime.fromtimestamp(end,BRT).isoformat(),
          "cobertura_desde":datetime.fromtimestamp(covered,BRT).isoformat() if covered is not None else None,
          "cobertura":"nao_disponivel" if covered is None else "janela_de_coleta" if covered<=start else "parcial",
          "escopo_entradas":"mensagem_direta_webhook_assinado_texto_e_outros_observados",
          "recebidas":None if texts is None else texts+other,"recebidas_texto":texts,"recebidas_outras":other,
          "auto_respostas_aceitas":sent(),"encaminhamentos":handoff(),"conversas_encaminhadas":handoff(True),
          "humano_respostas_confirmadas":None,"humano_aceitas_sem_id":None,"humano_origem_incerta":None,
          "pendentes_atuais":stats[0],"humanas_abertas":stats[1],"em_revisao_origem":None,"auto_retomado":None,
          "aguardando_resposta_humana":None,
          "observacoes":["Mensagens diretas observadas pelo webhook assinado, não total garantido pelo provedor. Outros tipos não entram no autoatendimento de texto.",
          "Aceitação Meta não comprova entrega. A Central não observa autoria humana comprovada nas DMs; não inferir humano de done.",
          "Encaminhamentos são transições registradas, não confirmação de conversa no WhatsApp. Fila abaixo representa estados no Instagram."]}
    if list_queue:
        rows=conn.execute("""SELECT sender_id,state,updated_at FROM handoff WHERE recipient_id=? AND state IN ('pending','human')
           ORDER BY updated_at DESC,sender_id LIMIT ? OFFSET ?""",(account,size,(page-1)*size)).fetchall()
        view["fila_pagina"]=page;view["fila_tamanho"]=size;view["fila_total"]=sum(stats)
        view["fila"]=[{"contato":r[0],"estado":"aguardando_humano" if r[1]=="pending" else "humano",
                       "atualizado_em":r[2]} for r in rows]
    return view
