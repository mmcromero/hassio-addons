"""Métricas mínimas WA: conta SQLite isolada, sem texto/telefone no diário."""
import hashlib
import hmac
import secrets
from datetime import datetime, timezone, timedelta

BRT=timezone(timedelta(hours=-3))
RETENTION_SECONDS= 35 * 86400
KINDS = ("inbound_text", "handoff", "auto_accepted", "manual_confirmed",
         "manual_unlinked", "outgoing_uncertain")

def epoch(value):
    return int(datetime.fromisoformat(value.replace("Z","+00:00")).timestamp())

def ensure(db, stamp):
    ts=epoch(stamp)
    db.execute("""CREATE TABLE IF NOT EXISTS atendimento_metric_state (
      singleton INTEGER PRIMARY KEY CHECK(singleton=1), started_at INTEGER NOT NULL,
      mac_key BLOB NOT NULL, last_pruned INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS atendimento_metric_event (
      kind TEXT NOT NULL, event_ref BLOB NOT NULL, contact_ref BLOB NOT NULL,
      at INTEGER NOT NULL, PRIMARY KEY(kind,event_ref))""")
    db.execute("CREATE INDEX IF NOT EXISTS atendimento_metric_window ON atendimento_metric_event(kind,at)")
    cur=db.execute("SELECT 1 FROM atendimento_metric_state WHERE singleton=1").fetchone()
    if cur is None:
        db.execute("INSERT INTO atendimento_metric_state VALUES(1,?,?,?)",(ts,secrets.token_bytes(32),ts))
    prune(db,ts)

def prune(db,ts):
    changed=db.execute("UPDATE atendimento_metric_state SET last_pruned=? WHERE singleton=1 AND last_pruned<=?",
                       (ts,ts-86400)).rowcount
    if changed:
        db.execute("DELETE FROM atendimento_metric_event WHERE at<?",(ts-RETENTION_SECONDS,))

def record(db,kind,contact,event,stamp):
    if kind not in KINDS or not isinstance(contact,str) or not contact or not isinstance(event,str) or not event:
        raise ValueError("metric_identity")
    ts=epoch(stamp)
    row=db.execute("SELECT mac_key FROM atendimento_metric_state WHERE singleton=1").fetchone()
    if row is None:
        raise ValueError("metric_state_missing")
    key=bytes(row[0])
    def ref(domain,value):
        return hmac.new(key,(domain+"\x00"+value).encode(),hashlib.sha256).digest()
    db.execute("""INSERT OR IGNORE INTO atendimento_metric_event(kind,event_ref,contact_ref,at)
                  VALUES(?,?,?,?)""",
               (kind,ref("event",contact+"\x00"+event),ref("contact",contact),ts))
    prune(db,ts)

def report(db,stamp,list_queue=False,page=1,size=25):
    end=epoch(stamp);start=end-86400
    row=db.execute("SELECT started_at FROM atendimento_metric_state WHERE singleton=1").fetchone()
    covered=int(row[0]) if row is not None else None
    def count(kind,distinct=False):
        if covered is None:return None
        op="COUNT(DISTINCT contact_ref)" if distinct else "COUNT(*)"
        return db.execute(f"SELECT {op} FROM atendimento_metric_event WHERE kind=? AND at>=? AND at<?",
                          (kind,max(covered,start),end)).fetchone()[0]
    stats=db.execute("""SELECT COUNT(*) FILTER(WHERE status='pending' AND choice_state NOT IN ('origin_review','opted_in')),
      COUNT(*) FILTER(WHERE status='human'), COUNT(*) FILTER(WHERE status='pending' AND choice_state='origin_review'),
      COUNT(*) FILTER(WHERE status='pending' AND choice_state='opted_in')
      FROM conversations""").fetchone()
    view={"inicio_janela":datetime.fromtimestamp(start,BRT).isoformat(),
          "fim_janela":datetime.fromtimestamp(end,BRT).isoformat(),
          "cobertura_desde":datetime.fromtimestamp(covered,BRT).isoformat() if covered is not None else None,
          "cobertura":"nao_disponivel" if covered is None else "janela_de_coleta" if covered<=start else "parcial",
          "escopo_entradas":"texto_direto_recebido_na_central_antes_da_politica",
          "recebidas":count("inbound_text"),"recebidas_texto":count("inbound_text"),"recebidas_outras":None,
          "auto_respostas_aceitas":count("auto_accepted"),
          "encaminhamentos":count("handoff"),"conversas_encaminhadas":count("handoff",True),
          "humano_respostas_confirmadas":count("manual_confirmed"),
          "humano_aceitas_sem_id":count("manual_unlinked"),
          "humano_origem_incerta":count("outgoing_uncertain"),
          "pendentes_atuais":stats[0],"humanas_abertas":stats[1],"em_revisao_origem":stats[2],
          "auto_retomado":stats[3],
          "aguardando_resposta_humana":None,
          "observacoes":["Cobertura mede eventos observados na Central, não todos recebidos pelo provedor. Mídia/grupos não entram na rota de texto.",
          "Envio aceito pelo provedor não prova entrega. Origem de saída incerta não equivale a resposta humana.",
          "Pendências atuais são estados, não prova de mensagem sem resposta humana; a cobertura não permite inferir todas as respostas fora da Central."]}
    if list_queue:
        rows=db.execute("""SELECT sender_id,status,choice_state,updated_at FROM conversations
         WHERE status IN ('pending','human') ORDER BY updated_at DESC,sender_id LIMIT ? OFFSET ?""",
                        (size,(page-1)*size)).fetchall()
        view["fila_pagina"]=page;view["fila_tamanho"]=size;view["fila_total"]=sum(stats)
        view["fila"]=[{"contato":r[0],"estado":("em_revisao_origem" if r[1]=="pending" and r[2]=="origin_review" else
          "auto_retomado" if r[1]=="pending" and r[2]=="opted_in" else "aguardando_humano" if r[1]=="pending" else "humano"),
          "atualizado_em":r[3]} for r in rows]
    return view
