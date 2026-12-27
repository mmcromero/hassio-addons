"""Check-in state and narrow Google Wallet adapter. No credentials in state."""
from __future__ import annotations
import copy
import html
import time
from datetime import datetime, timezone
import json
import math
import os
import re
import tempfile
import stat
import threading
import uuid
from pathlib import Path
from urllib.parse import quote

SCOPE = "https://www.googleapis.com/auth/wallet_object.issuer"
BASE = "https://walletobjects.googleapis.com/walletobjects/v1"
ID = re.compile(r"^[0-9]+\.[A-Za-z0-9_.-]+$")


NOTICE_CATEGORIES = {"local": "Onde estamos", "promocao": "Promoções", "site": "Novidades da loja"}
NOTICE_LIMIT = 3
NOTICE_WINDOW = 86400


def utc_iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class NoticeRefused(ValueError):
    """Definite remote refusal; never interpreted as delivery."""


class Rejected(ValueError):
    pass


class NotConfirmed(RuntimeError):
    pass


def coordinates(value):
    if not isinstance(value, dict):
        raise Rejected("Local inválido.")
    result = {}
    for name, limit in (("latitude", 90), ("longitude", 180)):
        x = value.get(name)
        if type(x) not in (int, float) or not -limit <= x <= limit or not math.isfinite(x):
            raise Rejected("Confira a latitude e a longitude.")
        result[name] = round(x, 7)
    return result


def location(name, lat, lon, address=None):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
        raise Rejected("Dê um nome de até 100 caracteres ao local.")
    point = {"name": name.strip(), **coordinates({"latitude": lat, "longitude": lon})}
    if address is not None:
        if not isinstance(address, str) or len(address.strip()) > 180:
            raise Rejected("Confira o endereço de referência.")
        if address.strip():
            point["address"] = address.strip()
    return point


class GoogleWallet:
    def __init__(self, class_id, session=None):
        if not isinstance(class_id, str) or not ID.fullmatch(class_id):
            raise Rejected("Identificador da classe do Google Wallet inválido.")
        if session is None:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession
            creds, _ = google.auth.default(scopes=[SCOPE])
            session = AuthorizedSession(creds)
        self.url = BASE + "/genericClass/" + quote(class_id, safe="")
        self.class_id = class_id
        self.session = session

    def _request(self, method, **kwargs):
        try:
            r = self.session.request(method, self.url, timeout=10, allow_redirects=False, **kwargs)
        except Exception:
            raise NotConfirmed("Sem confirmação do Google Wallet. Confira a conexão e tente de novo.") from None
        if r.status_code != 200:
            raise NotConfirmed(f"Google Wallet respondeu HTTP {r.status_code}; alteração não confirmada.")
        try:
            body = r.json()
            if body.get("id") != self.class_id:
                raise ValueError
            raw = body.get("merchantLocations", [])
            if not isinstance(raw, list):
                raise ValueError
            return [coordinates(x) for x in raw]
        except (ValueError, TypeError, AttributeError):
            raise NotConfirmed("Resposta inesperada do Google Wallet; alteração não confirmada.") from None

    def verify_pair(self, object_id):
        if not isinstance(object_id, str) or not ID.fullmatch(object_id) or object_id.split(".")[0] != self.class_id.split(".")[0]:
            raise Rejected("Objeto do cartão inválido.")
        locations = self._request("GET")
        try:
            r = self.session.request("GET", BASE + "/genericObject/" + quote(object_id, safe=""), timeout=10, allow_redirects=False)
            if r.status_code != 200:
                raise NotConfirmed(f"Google Wallet respondeu HTTP {r.status_code}; cartão não confirmado.")
            obj = r.json()
            if obj.get("id") != object_id:
                raise NotConfirmed("O Google retornou um identificador de cartão diferente do configurado.")
            if obj.get("classId") != self.class_id:
                raise NotConfirmed("O cartão retornado pertence a outra classe.")
            # Google documents active as a legacy alias for ACTIVE and omitted
            # state as ACTIVE for GenericObject. Reject all other explicit states.
            if obj.get("state", "ACTIVE") not in ("ACTIVE", "active"):
                raise NotConfirmed("O cartão configurado não está ativo no Google Wallet.")
            if obj.get("merchantLocations"):
                raise NotConfirmed("O cartão tem locais próprios; é preciso reconciliar antes de ativar o painel.")
        except NotConfirmed:
            raise
        except Exception:
            raise NotConfirmed("Não consegui verificar o cartão no Google Wallet.") from None
        return len(locations)

    def _message_object(self, object_id, method="GET", **kwargs):
        if not ID.fullmatch(object_id) or object_id.split(".")[0] != self.class_id.split(".")[0]:
            raise Rejected("Cartão inválido.")
        try:
            reply = self.session.request(method, BASE + "/genericObject/" + quote(object_id, safe=""),
                                         timeout=15, allow_redirects=False, **kwargs)
            if reply.status_code != 200:
                raise NotConfirmed(f"Google Wallet respondeu HTTP {reply.status_code}; mensagem não confirmada.")
            obj=reply.json()
            if obj.get("id") != object_id or obj.get("classId") != self.class_id or obj.get("state", "ACTIVE") not in ("ACTIVE","active"):
                raise NotConfirmed("O cartão ativo não foi confirmado.")
            messages=obj.get("messages", [])
            if not isinstance(messages,list) or any(not isinstance(x,dict) for x in messages):
                raise NotConfirmed("Lista de mensagens inesperada.")
            return messages
        except (Rejected, NotConfirmed):
            raise
        except Exception:
            raise NotConfirmed("Não consegui consultar os avisos no Google.") from None

    def _posted(self, object_id, entry):
        expected=entry["message"]
        return any(m.get("id")==expected["id"] and m.get("header")==expected["header"]
                   and m.get("body")==expected["body"]
                   and m.get("messageType") in ("TEXT_AND_NOTIFY","textAndNotify")
                   for m in self._message_object(object_id))

    def prepare_notice(self, object_id, history, now):
        current=self._message_object(object_id)
        # Only when necessary, remove expired messages sent by this panel and
        # verified against the journal. Preserve every other message and field.
        if len(current)>=10:
            known={x["id"]:x for x in history if x["status"]=="sent" and x["expires"]<=now}
            def expired_owned(m):
                e=known.get(m.get("id"))
                return (e is not None and m.get("header")==e["message"]["header"] and
                        m.get("body")==e["message"]["body"])
            remaining=[m for m in current if not expired_owned(m)]
            if len(remaining)>=10:
                raise Rejected("Os 10 espaços de avisos do cartão estão ocupados. Nenhum foi removido.")
            self._message_object(object_id,"PATCH",json={"messages":remaining})
            after=self._message_object(object_id)
            if len(after)>=10 or {m.get("id") for m in after}!={m.get("id") for m in remaining}:
                raise NotConfirmed("Não consegui confirmar a liberação de espaço para avisos.")

    def post_notice(self, object_id, entry):
        try:
            reply=self.session.request("POST",BASE+"/genericObject/"+quote(object_id,safe="")+"/addMessage",
                json={"message":entry["message"]},timeout=15,allow_redirects=False)
        except Exception:
            raise NotConfirmed("Envio sem confirmação. Confira o histórico antes de qualquer novo envio.") from None
        if reply.status_code in (400,401,403,404,429):
            raise NoticeRefused(f"Google recusou o aviso (HTTP {reply.status_code}).")
        if reply.status_code != 200:
            raise NotConfirmed("Envio sem confirmação. Confira o histórico antes de qualquer novo envio.")
        if not self._posted(object_id,entry):
            raise NotConfirmed("O Google respondeu, mas o aviso ainda não foi localizado. Não reenvie.")

    def replace(self, point):
        expected = [] if point is None else [coordinates(point)]
        self._request("PATCH", json={"merchantLocations": expected})
        if self._request("GET") != expected:
            raise NotConfirmed("O local ainda não foi confirmado no Google Wallet. Tente novamente.")


class CredentialSetup:
    """Owner-only ingestion of a service-account file, never echoed or logged."""
    def __init__(self, path, class_id, object_id, account, factory=None):
        if not ID.fullmatch(class_id) or not ID.fullmatch(object_id) or not re.fullmatch(r"[^@\s]+@[^@\s]+\.iam\.gserviceaccount\.com", account):
            raise Rejected("Configure classe, objeto e conta de serviço do cartão.")
        self.path = Path(path)
        self.class_id, self.object_id, self.account = class_id, object_id, account
        self.factory = factory or self._make_wallet
        self.ready = False
        self.locations_count = None

    def _validate(self, data):
        if (not isinstance(data, dict) or data.get("type") != "service_account"
                or data.get("client_email") != self.account
                or data.get("token_uri") != "https://oauth2.googleapis.com/token"
                or data.get("universe_domain", "googleapis.com") != "googleapis.com"
                or not isinstance(data.get("private_key"), str)
                or not data["private_key"].startswith("-----BEGIN PRIVATE KEY-----")
                or not len(data["private_key"]) <= 8192):
            raise Rejected("O arquivo não pertence à conta de serviço configurada.")
        # Use only fields needed by Google auth, preventing external endpoints or alternate realms.
        return {k: data[k] for k in ("type", "client_email", "token_uri", "private_key", "private_key_id") if k in data}

    def _make_wallet(self, data):
        from google.oauth2.service_account import Credentials
        from google.auth.transport.requests import AuthorizedSession
        creds = Credentials.from_service_account_info(data, scopes=[SCOPE])
        return GoogleWallet(self.class_id, AuthorizedSession(creds))

    def connect(self, data=None):
        new = data is not None
        try:
            if not new:
                fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as stream:
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid() or not 0 < info.st_size <= 16384:
                        raise Rejected("Arquivo de credencial local inválido.")
                    data = json.loads(stream.read(16385))
            safe = self._validate(data)
            wallet = self.factory(safe)
            count = wallet.verify_pair(self.object_id)
            if new:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".wallet-credential-")
                try:
                    with os.fdopen(fd, "w") as stream:
                        json.dump(safe, stream)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(name, self.path)
                finally:
                    if os.path.exists(name):
                        os.unlink(name)
            self.locations_count = count
            self.ready = True
            return wallet
        except (Rejected, NotConfirmed):
            raise
        except FileNotFoundError:
            raise Rejected("Nenhuma credencial instalada. Selecione o arquivo JSON.") from None
        except Exception:
            raise NotConfirmed("Não consegui validar a credencial ou conectar ao Google Wallet.") from None


class SimulatedWallet:
    def __init__(self):
        self.remote_locations = []

    def replace(self, point):
        self.remote_locations = [] if point is None else [coordinates(point)]


class Checkin:
    def __init__(self, path, wallet, mode, setup=None, clock=None):
        self.path = Path(path)
        self.wallet = wallet
        self.mode = mode
        self.setup = setup
        self.lock = threading.Lock()
        self.clock = clock or time.time

    def _read(self):
        try:
            return json.loads(self.path.read_text())
        except FileNotFoundError:
            return {"favorites": {}, "active": None, "pending": None}

    def _write(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".checkin-")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(state, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def _individual(self):
        if self.mode!="google" or self.setup is None or not self.setup.ready or self.wallet is None:
            raise Rejected("Conecte o Google Wallet real.")
        from issuance import IndividualIssuer, sign_save_link
        return IndividualIssuer(self.wallet,self.setup.object_id,self.path.parent/"issuance.sqlite3",
                                lambda i,c:sign_save_link(self.wallet.session.credentials,i,c))

    def individual_status(self):
        with self.lock:
            state=self._read()
            if not state.get("individual_prepared"):
                return {"prepared":False,"active":False}
            return {"prepared":True,"active":True,**self._individual().count()}

    def individual_change(self, body):
        if not isinstance(body,dict) or body not in ({"action":"prepare"},{"action":"activate","confirmed":True}):
            raise Rejected("Solicitação de emissão inválida.")
        with self.lock:
            state=self._read()
            issuer=self._individual()
            if body["action"]=="prepare":
                if state.get("pending"):
                    raise Rejected("Confirme o local pendente antes de preparar cartões.")
                issuer.prepare()
                issuer.replace_locations(state.get("active"))
                state["individual_prepared"]=True
            else:
                if not state.get("individual_prepared"):
                    raise Rejected("Prepare os cartões individuais primeiro.")
                # Compatibility with the cached old UI. Preparation already
                # establishes the destination; no second switch or count gate.
                # Historical pending messages retain their original target.
            state["individual_active"]=True
            self._write(state)
            return {"prepared":True,"active":True,**issuer.count()}

    def add_barcode(self):
        with self.lock:
            if not self._read().get("individual_prepared"):
                return 0
            return self._individual().add_barcode()

    def issue_individual(self, session):
        with self.lock:
            if not self._read().get("individual_prepared"):
                raise Rejected("Emissão ainda não disponível.")
            return self._individual().issue(session)

    @staticmethod
    def _notice_target(state):
        return "individual" if state.get("individual_prepared") else "legacy"

    @staticmethod
    def _recent_notices(history, target, now):
        # The old shared object and new individual class are distinct Wallet
        # destinations. Keep every historical receipt; only count reservations
        # against the destination that actually received (or may have received)
        # that notice. Pre-target records were always legacy. Unknown values
        # are conservatively counted for either target.
        return [x for x in history if x["created"]>now-NOTICE_WINDOW and
                x["status"] in ("pending","sent") and
                (x.get("target","legacy")==target or x.get("target","legacy") not in ("legacy","individual"))]

    def _result(self, state):
        result = {"mode": self.mode, **copy.deepcopy(state)}
        if self.setup is not None:
            result["connection_ready"] = self.setup.ready
            result["credential_installed"] = self.setup.path.is_file()
            result["remote_locations_count"] = self.setup.locations_count
        # A local reservation counts even after an ambiguous POST response.
        history=state.get("notices",[])
        now=self.clock()
        result.pop("notices",None)
        result["notice_history"]=[{k:x[k] for k in ("id","category","title","body","expires","created","status")}
                                  | {"target":x.get("target","legacy")}
                                  for x in reversed(history[-30:])]
        result["individual_prepared"]=bool(state.get("individual_prepared"))
        # A prepared individual class is the only destination for future
        # notices. Old persisted false flags cannot silently misroute them.
        result["individual_active"]=bool(state.get("individual_prepared"))
        result["notice_remaining"]=max(0,NOTICE_LIMIT-len(self._recent_notices(history,self._notice_target(state),now)))
        result["notices_enabled"]=bool(self.mode=="google" and self.setup is not None and self.setup.ready)
        return result

    def notice(self, body):
        if not isinstance(body,dict):
            raise Rejected("Solicitação inválida.")
        with self.lock:
            if self.mode!="google" or self.setup is None or not self.setup.ready or self.wallet is None:
                raise Rejected("Conecte o Google Wallet real antes de enviar avisos.")
            state=self._read()
            history=state.setdefault("notices",[])
            now=int(self.clock())
            if body=={"action":"reconcile"}:
                for row in history:
                    if row["status"]=="pending":
                        posted=self._individual().posted(row) if row.get("target")=="individual" else self.wallet._posted(self.setup.object_id,row)
                        if posted: row["status"]="sent"
                self._write(state)
                return self._result(state)
            required={"action","id","category","title","body","expires","confirmed"}
            if set(body)!=required or body["action"]!="send" or body["confirmed"] is not True:
                raise Rejected("Revise e confirme o aviso antes de notificar clientes.")
            ident,category,title,content,expires=(body[k] for k in ("id","category","title","body","expires"))
            if (not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{32}",ident)
                    or not isinstance(category,str) or category not in NOTICE_CATEGORIES
                    or not isinstance(title,str) or not 1<=len(title.strip())<=80
                    or not isinstance(content,str) or not 1<=len(content.strip())<=500
                    or type(expires) is not int or not now<expires<=now+7*NOTICE_WINDOW):
                raise Rejected("Confira categoria, título, mensagem e validade (até sete dias).")
            ident="umdoislab-"+ident
            prior=next((r for r in history if r["id"]==ident),None)
            if prior is not None:
                if (prior["category"],prior["title"],prior["body"],prior["expires"])!=(category,title.strip(),content.strip(),expires):
                    raise Rejected("Este aviso já possui outro conteúdo. Abra um novo rascunho.")
                return self._result(state)
            destination=self._notice_target(state)
            recent=self._recent_notices(history,destination,now)
            if any(x["status"]=="pending" for x in recent):
                raise Rejected("Existe envio sem confirmação neste destino. Confira o histórico; não reenvie automaticamente.")
            if len(recent)>=NOTICE_LIMIT:
                raise Rejected("Limite de três notificações em 24 horas atingido neste destino.")
            individual=destination=="individual"
            target=self._individual() if individual else self.wallet
            if individual: target.prepare_notice(history,now)
            else: target.prepare_notice(self.setup.object_id,history,now)
            row={"target":"individual" if individual else "legacy","id":ident,"category":category,"title":title.strip(),"body":content.strip(),"expires":expires,
                 "created":now,"status":"pending","message":{"id":ident,"header":title.strip(),
                     "body":html.escape(content.strip(),quote=False), "messageType":"TEXT_AND_NOTIFY",
                     "displayInterval":{"start":{"date":utc_iso(now)},"end":{"date":utc_iso(expires)}}}}
            history.append(row)
            self._write(state)  # durable reservation BEFORE POST
            try:
                if individual: target.post_notice(row)
                else: target.post_notice(self.setup.object_id,row)
            except NoticeRefused as exc:
                row["status"]="refused"
                self._write(state)
                raise Rejected(str(exc)) from None
            row["status"]="sent"
            self._write(state)
            return self._result(state)

    def connect(self, body):
        with self.lock:
            if self.setup is None or self.mode != "google" or not isinstance(body, dict):
                raise Rejected("Conexão indisponível.")
            if set(body) == {"credential"} and isinstance(body["credential"], dict):
                self.wallet = self.setup.connect(body["credential"])
            elif body == {"retry": True}:
                self.wallet = self.setup.connect()
            else:
                raise Rejected("Selecione o arquivo JSON da conta de serviço.")
            return self._result(self._read())

    def view(self):
        with self.lock:
            return self._result(self._read())

    def change(self, body):
        if not isinstance(body, dict):
            raise Rejected("Solicitação inválida.")
        with self.lock:
            if self.setup is not None and not self.setup.ready:
                raise NotConfirmed("Conecte o Google Wallet antes de alterar locais.")
            state = self._read()
            cmd = body.get("action")
            if cmd in ("save", "new"):
                point = location(body.get("name"), body.get("latitude"), body.get("longitude"), body.get("address"))
                remember = cmd == "save" or body.get("remember") is True
                if remember:
                    favorites = state["favorites"]
                    key = next((k for k, v in favorites.items()
                                if v["name"].casefold() == point["name"].casefold()), None)
                    if key is None and len(favorites) >= 100:
                        raise Rejected("A lista de favoritos atingiu o limite.")
                    favorites[key or uuid.uuid4().hex] = point
                if cmd == "save":
                    self._write(state)
                    return self._result(state)
            elif cmd == "favorite":
                key = body.get("id")
                if not isinstance(key, str) or key not in state["favorites"]:
                    raise Rejected("Local salvo não encontrado.")
                point = state["favorites"][key]
            elif cmd == "end":
                point = None
            elif cmd == "retry":
                if state["pending"] is None:
                    raise Rejected("Não há alteração para confirmar.")
                point = state["pending"]["point"]
            else:
                raise Rejected("Ação inválida.")

            state["pending"] = {"point": point}
            self._write(state)
            self.wallet.replace(point)
            if state.get("individual_prepared"):
                self._individual().replace_locations(point)
            if self.setup is not None:
                self.setup.locations_count = int(point is not None)
            state["active"] = point
            state["pending"] = None
            self._write(state)
            return self._result(state)
