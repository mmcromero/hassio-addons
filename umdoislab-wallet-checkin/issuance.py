"""Anonymous individual Wallet issuance. No user identity or Google account data."""
from __future__ import annotations
from contextlib import closing, contextmanager
import hashlib
import re
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote
from card import BARCODE
from checkin import BASE, ID, NotConfirmed, Rejected, coordinates, NoticeRefused

RESTRICTION = "ONE_USER_ALL_DEVICES"
# Google REST may return the documented deprecated alias even for a canonical insert.
RESTRICTION_READ = frozenset((RESTRICTION, "oneUserAllDevices"))
SESSION = re.compile(r"[a-f0-9]{64}")
# Only existing approved visual and contact fields; never copy legacy
# notifications, links to other objects, redemption, or personal data.
CLASS_APPEARANCE = ("classTemplateInfo", "imageModulesData", "textModulesData",
                    "linksModuleData", "appLinkData", "merchantLocations")
OBJECT_APPEARANCE = ("genericType", "cardTitle", "header", "subheader", "hexBackgroundColor",
                     "logo", "wideLogo", "heroImage", "imageModulesData", "textModulesData",
                     "linksModuleData", "appLinkData", "valueAddedModuleData")


class RateLimited(Rejected):
    pass


class IndividualIssuer:
    def __init__(self, wallet, old_object, database, sign, clock=time.time):
        self.wallet = wallet
        self.old_class = wallet.class_id
        self.old_object = old_object
        self.issuer = self.old_class.split(".")[0]
        if not ID.fullmatch(old_object) or old_object.split(".")[0] != self.issuer:
            raise Rejected("Objeto original inválido.")
        self.class_id = self.old_class + "_individual_v1"
        self.prefix = self.issuer + ".umdoislab_individual_"
        self.database = Path(database)
        self.sign = sign
        self.clock = clock
        self.database.parent.mkdir(parents=True, exist_ok=True)
        # No account IDs, IP addresses or plaintext browser identifiers.
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS issued (session_hash TEXT PRIMARY KEY, object_id TEXT UNIQUE NOT NULL, created INTEGER NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS issued_created ON issued(created)")

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.database, timeout=5)) as db:
            self.database.chmod(0o600)
            with db: yield db

    def _request(self, method, resource, *, missing=False, conflict=False, **kwargs):
        try:
            r = self.wallet.session.request(method, BASE + "/" + resource, timeout=15,
                                            allow_redirects=False, **kwargs)
            if missing and r.status_code == 404:
                return None
            if conflict and r.status_code == 409:
                return None
            if r.status_code != 200:
                raise NotConfirmed(f"Google Wallet respondeu HTTP {r.status_code}.")
            result = r.json()
            if not isinstance(result, dict):
                raise ValueError
            return result
        except NotConfirmed:
            raise
        except Exception:
            raise NotConfirmed("Operação Google Wallet sem confirmação.") from None

    @staticmethod
    def _resource(kind, ident):
        return kind + "/" + quote(ident, safe="")

    def _read_class(self, *, missing=False):
        data = self._request("GET", self._resource("genericClass", self.class_id), missing=missing)
        if data is not None and (data.get("id") != self.class_id or
                                 data.get("multipleDevicesAndHoldersAllowedStatus") not in RESTRICTION_READ):
            raise NotConfirmed("Classe individual não corresponde à restrição aprovada.")
        return data

    def prepare(self):
        """Explicit private operator action; idempotent, never patches legacy."""
        if self._read_class(missing=True) is not None:
            return self.class_id
        old = self._request("GET", self._resource("genericClass", self.old_class))
        if old.get("id") != self.old_class:
            raise NotConfirmed("Classe original não confirmada.")
        data = {k: old[k] for k in CLASS_APPEARANCE if k in old}
        data.update(id=self.class_id, multipleDevicesAndHoldersAllowedStatus=RESTRICTION)
        self._request("POST", "genericClass", json=data, conflict=True)
        self._read_class()
        return self.class_id

    def replace_locations(self, point):
        self._read_class()
        expected = [] if point is None else [coordinates(point)]
        self._request("PATCH", self._resource("genericClass", self.class_id),
                      json={"merchantLocations":expected})
        current=self._read_class().get("merchantLocations",[])
        if not isinstance(current,list) or [coordinates(x) for x in current]!=expected:
            raise NotConfirmed("Local dos cartões individuais não confirmado.")

    def _messages(self):
        messages=self._read_class().get("messages",[])
        if not isinstance(messages,list) or any(not isinstance(x,dict) for x in messages):
            raise NotConfirmed("Lista de avisos individuais inesperada.")
        return messages

    def posted(self, entry):
        m=entry["message"]
        return any(x.get("id")==m["id"] and x.get("header")==m["header"] and x.get("body")==m["body"]
                   and x.get("messageType") in ("TEXT_AND_NOTIFY","textAndNotify") for x in self._messages())

    def prepare_notice(self, history, now):
        current=self._messages()
        if len(current)>=10:
            known={x["id"]:x for x in history if x.get("target")=="individual" and x["status"]=="sent" and x["expires"]<=now}
            remaining=[x for x in current if not (x.get("id") in known and x.get("header")==known[x["id"]]["message"]["header"] and x.get("body")==known[x["id"]]["message"]["body"])]
            if len(remaining)>=10:
                raise Rejected("Os dez espaços de avisos individuais estão ocupados.")
            self._request("PATCH", self._resource("genericClass",self.class_id),json={"messages":remaining})
            if {x.get("id") for x in self._messages()}!={x.get("id") for x in remaining}:
                raise NotConfirmed("Liberação de espaço não confirmada.")

    def post_notice(self, entry):
        try:
            reply=self.wallet.session.request("POST",BASE+"/"+self._resource("genericClass",self.class_id)+"/addMessage",
                json={"message":entry["message"]},timeout=15,allow_redirects=False)
        except Exception:
            raise NotConfirmed("Envio sem confirmação. Não reenvie.") from None
        if reply.status_code in (400,401,403,404,429):
            raise NoticeRefused(f"Google recusou o aviso (HTTP {reply.status_code}).")
        if reply.status_code!=200 or not self.posted(entry):
            raise NotConfirmed("Envio sem confirmação. Não reenvie.")

    def _reserve(self, session):
        if not isinstance(session, str) or not SESSION.fullmatch(session):
            raise Rejected("Sessão de emissão inválida.")
        digest = hashlib.sha256(session.encode()).hexdigest()
        now = int(self.clock())
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            saved = db.execute("SELECT object_id FROM issued WHERE session_hash=?", (digest,)).fetchone()
            if saved:
                return saved[0]
            # Limits on new objects (not on repeat visits); no reliance on
            # untrusted forwarded-IP headers or client supplied identifiers.
            if db.execute("SELECT count(*) FROM issued WHERE created > ?", (now-60,)).fetchone()[0] >= 20 or db.execute("SELECT count(*) FROM issued WHERE created > ?", (now-86400,)).fetchone()[0] >= 300:
                raise RateLimited("Muitas emissões. Tente novamente em alguns minutos.")
            ident = self.prefix + secrets.token_hex(16)
            db.execute("INSERT INTO issued VALUES (?,?,?)", (digest, ident, now))
            return ident

    def issue(self, session):
        self._read_class()  # fail closed until privately prepared
        ident = self._reserve(session)
        resource = self._resource("genericObject", ident)
        obj = self._request("GET", resource, missing=True)
        if obj is None:
            old = self._request("GET", self._resource("genericObject", self.old_object))
            if old.get("id") != self.old_object or old.get("classId") != self.old_class:
                raise NotConfirmed("Modelo do cartão não confirmado.")
            payload = {k: old[k] for k in OBJECT_APPEARANCE if k in old}
            if not {"cardTitle","header"}.issubset(payload):
                raise NotConfirmed("Modelo visual incompleto.")
            payload.update(id=ident, classId=self.class_id, state="ACTIVE", barcode=dict(BARCODE))
            self._request("POST", "genericObject", json=payload, conflict=True)
            obj = self._request("GET", resource)
        if obj.get("id") != ident or obj.get("classId") != self.class_id or obj.get("state","ACTIVE") not in ("ACTIVE","active"):
            raise NotConfirmed("Objeto individual não confirmado.")
        # Only the short reference is signed; no account data or legacy
        # object and no stale local appearance is embedded in the JWT.
        return self.sign(ident, self.class_id)

    def add_barcode(self):
        """Put the QR on cards already saved. Idempotent; patches barcode only."""
        self._read_class()
        idents, token, tokens = [self.old_object], None, set()
        for _ in range(1000):
            params = {"classId": self.class_id, "maxResults": 100}
            if token:
                params["token"] = token
            data = self._request("GET", "genericObject", params=params)
            for obj in data.get("resources", []):
                ident = obj.get("id")
                if not isinstance(ident, str) or not ident.startswith(self.prefix):
                    raise NotConfirmed("Lista retornou objeto inesperado.")
                if obj.get("barcode") != BARCODE:
                    idents.append(ident)
            token = data.get("pagination", {}).get("nextPageToken")
            if not token:
                break
            if token in tokens:
                raise NotConfirmed("Paginação repetida.")
            tokens.add(token)
        else:
            raise NotConfirmed("Lista incompleta.")
        for ident in idents:
            resource = self._resource("genericObject", ident)
            self._request("PATCH", resource, json={"barcode": dict(BARCODE)})
            if self._request("GET", resource).get("barcode") != BARCODE:
                raise NotConfirmed("QR não confirmado.")
        return len(idents)

    def count(self):
        """Snapshot of distinct active objects, not distinct human identities."""
        self._read_class()
        token = None
        seen = set()
        tokens = set()
        active = 0
        for _ in range(1000):
            params = {"classId": self.class_id, "maxResults": 100}
            if token:
                params["token"] = token
            data = self._request("GET", "genericObject", params=params)
            rows = data.get("resources", [])
            if not isinstance(rows, list):
                raise NotConfirmed("Contagem incompleta.")
            for obj in rows:
                if not isinstance(obj, dict) or obj.get("classId") != self.class_id or not isinstance(obj.get("id"), str) or not obj["id"].startswith(self.prefix):
                    raise NotConfirmed("Contagem retornou objeto inesperado.")
                if obj["id"] in seen:
                    raise NotConfirmed("Paginação retornou objeto repetido.")
                seen.add(obj["id"])
                active += int(obj.get("hasUsers") is True)
            p = data.get("pagination", {})
            if not isinstance(p, dict):
                raise NotConfirmed("Paginação inválida.")
            token = p.get("nextPageToken")
            if not token:
                return {"issued_objects":len(seen),"saved_objects":active,"as_of":int(self.clock()),
                        "metric":"objetos individuais com usuários; não pessoas únicas"}
            if not isinstance(token, str) or token in tokens:
                raise NotConfirmed("Paginação repetida.")
            tokens.add(token)
        raise NotConfirmed("Contagem incompleta; limite de páginas atingido.")


def sign_save_link(credentials, object_id, class_id, clock=time.time):
    from google.auth import jwt
    claims={"iss":credentials.service_account_email,"aud":"google","typ":"savetowallet",
            "iat":int(clock()),"origins":["https://umdoislab.com.br","https://homeassistant-1.taila6d74.ts.net"],
            "payload":{"genericObjects":[{"id":object_id,"classId":class_id}]}}
    encoded=jwt.encode(credentials.signer,claims).decode("ascii")
    return "https://pay.google.com/gp/v/save/" + encoded
