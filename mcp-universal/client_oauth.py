"""Local OAuth 2.1 pairing for the Universal MCP, not an upstream Forja grant.

Only an explicitly registered client and the configured identity can pair.
The owner obtains a random one-time pairing code locally. No OpenAI API key,
external identity provider, open redirect, or anonymous MCP route.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import hmac
import json
import logging
import os
import stat
import re
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from starlette.responses import HTMLResponse, JSONResponse, Response

SCOPE = "mcp:universal"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")
SHA = re.compile(r"[a-f0-9]{64}")
CLIENTS = {"https://chatgpt.com/oauth/client.json":
           "https://chatgpt.com/connector_platform_oauth_redirect"}
NO_CACHE = {"Cache-Control": "no-store", "Pragma": "no-cache",
            "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY"}
# A navigation form with Referrer-Policy: no-referrer sends Origin: null
# according to the Fetch Standard. Origin-only for the consent HTML preserves
# the same-origin POST check without disclosing its query/path.
CONSENT_HEADERS = {**NO_CACHE, "Referrer-Policy": "strict-origin"}
LOG = logging.getLogger(__name__)
class PairingRefusal(ValueError):
    pass

COOKIE = "__Host-universal-pairing"
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 24 * 3600
MAX_PENDING = 128  # bounded storage, not an owner deadline
CODE_TTL = 60

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def new_token():
    return secrets.token_urlsafe(32)

def fields(raw, required, optional=()):
    if len(raw) > 8192:
        raise ValueError
    rows = parse_qsl(raw.decode("ascii"), keep_blank_values=True,
                     strict_parsing=True, errors="strict", max_num_fields=16)
    result = dict(rows)
    if len(rows) != len(result) or not set(required) <= set(result) <= set(required) | set(optional):
        raise ValueError
    if any(len(v) > 2048 for v in result.values()):
        raise ValueError
    return result

async def body(receive):
    raw = b""
    while True:
        msg = await receive()
        if msg["type"] != "http.request":
            raise ValueError
        raw += msg.get("body", b"")
        if len(raw) > 8192:
            raise ValueError
        if not msg.get("more_body"):
            return raw

class ClientOAuth:
    """Fixed client, resource-bound authorization, persistent one-use rotation.

    Store only digests of pairing codes, authorization codes and grants.
    One SQLite transaction consumes each token; old refresh tokens cannot replay.
    State directory is provisioned and mode-checked by gateway startup.
    """
    def __init__(self, config, identities, db_path, clock=time.time):
        if set(config) != {"origin","client_id","identity","pairing_sha256"}:
            raise ValueError("invalid client-oauth configuration")
        self.origin = config["origin"]
        u = urlsplit(self.origin)
        if (u.scheme != "https" or not u.hostname or u.netloc != u.hostname
                or u.path or u.query or u.fragment):
            raise ValueError("invalid origin")
        self.resource = self.origin + "/mcp-universal"
        self.issuer = self.origin + "/mcp-universal-auth"
        self.client = config["client_id"]
        self.redirect = CLIENTS[self.client]
        self.agent = config["identity"]
        self.pair_hash = config["pairing_sha256"]
        if not SHA.fullmatch(self.pair_hash) or self.agent not in identities:
            raise ValueError("invalid pairing configuration")
        self.binding = digest(json.dumps([self.agent, identities[self.agent]["sha256"],
                                         self.client, self.redirect, self.resource]))
        self.db = Path(db_path)
        # The enclosing directory is private in production. Reject substitute
        # files and create the database with private permissions from byte zero.
        try:
            fd=os.open(self.db,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
            os.close(fd)
        except FileExistsError:
            pass
        st=self.db.lstat()
        if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or
                stat.S_IMODE(st.st_mode)!=0o600 or st.st_nlink!=1):
            raise ValueError("unprotected OAuth state")
        self.clock = clock
        with self._connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS grants(
                access TEXT PRIMARY KEY, refresh TEXT UNIQUE, binding TEXT NOT NULL,
                access_exp INTEGER NOT NULL, refresh_exp INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS codes(
                code TEXT PRIMARY KEY,binding TEXT NOT NULL,challenge TEXT NOT NULL,
                expiry INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS used_pairing(pair TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS pending_consent(
                request TEXT PRIMARY KEY,binding TEXT NOT NULL,state TEXT NOT NULL,
                challenge TEXT NOT NULL,nonce TEXT,created INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS codes_v2(
                code TEXT PRIMARY KEY,binding TEXT NOT NULL,challenge TEXT NOT NULL,
                expiry INTEGER NOT NULL,pair TEXT NOT NULL);
            """)

    @contextmanager
    def _connect(self):
        c=sqlite3.connect(self.db,timeout=5,isolation_level="IMMEDIATE")
        try:
            c.execute("PRAGMA secure_delete=ON")
            with c:
                yield c
        finally:
            c.close()

    def now(self):
        return int(self.clock())

    def metadata(self):
        return {"issuer":self.issuer,
                "authorization_endpoint":self.issuer+"/authorize",
                "token_endpoint":self.issuer+"/token",
                "revocation_endpoint":self.issuer+"/revoke",
                "client_id_metadata_document_supported":True,
                "authorization_response_iss_parameter_supported":True,
                "response_types_supported":["code"],
                "grant_types_supported":["authorization_code","refresh_token"],
                "code_challenge_methods_supported":["S256"],
                "token_endpoint_auth_methods_supported":["none"],
                "revocation_endpoint_auth_methods_supported":["none"],
                "scopes_supported":[SCOPE]}

    def resource_metadata(self):
        return {"resource":self.resource,"authorization_servers":[self.issuer],
                "bearer_methods_supported":["header"],"scopes_supported":[SCOPE]}

    def authorize(self, p):
        if not (p["client_id"] == self.client and p["redirect_uri"] == self.redirect
                and p["response_type"] == "code" and p["resource"] == self.resource
                and p["code_challenge_method"] == "S256" and TOKEN.fullmatch(p["code_challenge"])
                and p.get("scope", SCOPE) == SCOPE and 1 <= len(p["state"]) <= 256
                and re.fullmatch(r"(?:[A-Za-z0-9-]{1,35}(?: [A-Za-z0-9-]{1,35}){0,7})?",p.get("ui_locales",""))
                and p["state"].isascii() and p["state"].isprintable()):
            raise ValueError
        request=new_token()
        with self._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            # No time limit for the owner. Discard only oldest entries if the
            # bounded queue is full, and discard obsolete identity bindings.
            c.execute("DELETE FROM pending_consent WHERE binding<>?",(self.binding,))
            c.execute("INSERT INTO pending_consent VALUES(?,?,?,?,?,?)",
                      (digest(request),self.binding,p["state"],p["code_challenge"],None,self.now()))
            c.execute("DELETE FROM pending_consent WHERE request IN (SELECT request FROM pending_consent "
                      "ORDER BY created DESC,rowid DESC LIMIT -1 OFFSET ?)",(MAX_PENDING,))
        return self.issuer+"/consent?"+urlencode({"request":request})

    def consent_page(self, request):
        if not TOKEN.fullmatch(request):
            raise ValueError
        key=digest(request)
        browser=new_token()
        with self._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            updated=c.execute("UPDATE pending_consent SET nonce=? WHERE request=? AND binding=?",
                              (digest(browser),key,self.binding))
            if updated.rowcount!=1:
                raise ValueError
        # request is a validated URL-safe random token; no arbitrary HTML input.
        response=HTMLResponse(f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fábrica de Ideias — MCP Universal</title>
<h1>Conectar o ChatGPT ao MCP Universal</h1>
<p>Autorize apenas se você solicitou esta conexão. Use o código de pareamento
gerado localmente no Raspberry Pi. Ele não vence por tempo e só será consumido
quando a conexão for concluída. Não use uma senha ou chave da OpenAI.</p>
<form method="post" action="/mcp-universal-auth/consent">
<input type="hidden" name="request" value="{request}">
<label for="pair">Código de pareamento</label>
<input id="pair" type="password" name="pair" required autocomplete="off" maxlength="43">
<button type="submit">Autorizar acesso ao MCP Universal</button></form></html>""",
                              headers={**CONSENT_HEADERS,"Content-Security-Policy":
                                  "default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})
        response.set_cookie(COOKIE,browser,path="/",secure=True,
                            httponly=True,samesite="lax")
        return response

    def confirm(self, request, pair, browser):
        pair=pair.strip()
        if not TOKEN.fullmatch(request) or not TOKEN.fullmatch(browser):
            raise PairingRefusal("request_or_cookie")
        key=digest(request)
        code=new_token()
        with self._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT state,challenge,nonce FROM pending_consent WHERE request=? AND binding=?",
                          (key,self.binding)).fetchone()
            if not row or not row[2] or not hmac.compare_digest(row[2],digest(browser)):
                raise PairingRefusal("browser_binding")
            if not TOKEN.fullmatch(pair) or not hmac.compare_digest(self.pair_hash,digest(pair)):
                raise PairingRefusal("pairing_code")
            if c.execute("SELECT 1 FROM used_pairing WHERE pair=?",(self.pair_hash,)).fetchone():
                raise PairingRefusal("already_used")
            state,challenge,_=row
            c.execute("DELETE FROM codes_v2 WHERE expiry<=?",(self.now(),))
            c.execute("DELETE FROM pending_consent WHERE request=?",(key,))
            c.execute("INSERT INTO codes_v2 VALUES(?,?,?,?,?)",
                      (digest(code),self.binding,challenge,self.now()+CODE_TTL,self.pair_hash))
        return self.redirect+"?"+urlencode({"code":code,"state":state,"iss":self.issuer})

    def _issue(self,c):
        access,refresh=new_token(),new_token()
        now=self.now()
        c.execute("DELETE FROM grants WHERE refresh_exp<=?",(now,))
        c.execute("INSERT INTO grants VALUES(?,?,?,?,?)",
                  (digest(access),digest(refresh),self.binding,now+ACCESS_TTL,now+REFRESH_TTL))
        return {"access_token":access,"refresh_token":refresh,"expires_in":ACCESS_TTL,
                "token_type":"Bearer","scope":SCOPE}

    def token(self,p):
        if p["client_id"]!=self.client or p["resource"]!=self.resource:
            raise ValueError
        with self._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if p["grant_type"]=="authorization_code":
                if (p["redirect_uri"]!=self.redirect or not TOKEN.fullmatch(p["code"])
                        or not VERIFIER.fullmatch(p["code_verifier"])):
                    raise ValueError
                row=c.execute("SELECT challenge,expiry,pair FROM codes_v2 WHERE code=? AND binding=?",
                              (digest(p["code"]),self.binding)).fetchone()
                proof=base64.urlsafe_b64encode(hashlib.sha256(p["code_verifier"].encode()).digest()).decode().rstrip("=")
                if (not row or row[1]<=self.now() or not hmac.compare_digest(row[0],proof)
                        or not hmac.compare_digest(row[2],self.pair_hash)):
                    raise ValueError
                # Commit consumption only with the actual grant. Abandoned or
                # stale third-party client flows do not burn the owner's code.
                c.execute("INSERT INTO used_pairing VALUES(?)",(self.pair_hash,))
                c.execute("DELETE FROM codes_v2 WHERE pair=?",(self.pair_hash,))
                c.execute("DELETE FROM pending_consent WHERE binding=?",(self.binding,))
            elif p["grant_type"]=="refresh_token":
                if not TOKEN.fullmatch(p["refresh_token"]) or p.get("scope",SCOPE)!=SCOPE:
                    raise ValueError
                cur=c.execute("DELETE FROM grants WHERE refresh=? AND binding=? AND refresh_exp>?",
                              (digest(p["refresh_token"]),self.binding,self.now()))
                if cur.rowcount!=1:
                    raise ValueError
            else:
                raise ValueError
            return self._issue(c)

    def identify(self,value):
        if not TOKEN.fullmatch(value):
            return None
        with self._connect() as c:
            row=c.execute("SELECT 1 FROM grants WHERE access=? AND binding=? AND access_exp>?",
                          (digest(value),self.binding,self.now())).fetchone()
        return self.agent if row else None

    def revoke(self,p):
        if p["client_id"]!=self.client or not TOKEN.fullmatch(p["token"]):
            raise ValueError
        h=digest(p["token"])
        with self._connect() as c:
            c.execute("DELETE FROM grants WHERE binding=? AND (access=? OR refresh=?)",
                      (self.binding,h,h))

    async def respond(self,scope,receive,send):
        path=scope["path"]
        method=scope["method"]
        # The existing Funnel maps explicit external paths to these exact paths.
        headers=scope["headers"]
        def vals(k):return [v.decode("ascii") for name,v in headers if name.lower()==k]
        try:
            if vals(b"host") != [urlsplit(self.origin).netloc]:
                raise ValueError
            q=scope["query_string"]
            if path=="/.well-known/oauth-protected-resource/mcp-universal" and method=="GET" and not q:
                response=JSONResponse(self.resource_metadata(),headers=NO_CACHE)
            elif path=="/.well-known/oauth-authorization-server/mcp-universal-auth" and method=="GET" and not q:
                response=JSONResponse(self.metadata(),headers=NO_CACHE)
            elif path=="/mcp-universal-auth/authorize" and method=="GET":
                p=fields(q,("client_id","redirect_uri","resource","response_type","code_challenge",
                            "code_challenge_method","state"),("scope","ui_locales"))
                response=Response(status_code=302,headers={**NO_CACHE,"Location":self.authorize(p)})
            elif path=="/mcp-universal-auth/consent" and method=="GET":
                response=self.consent_page(fields(q,("request",))["request"])
            elif method=="POST" and not q and path in ("/mcp-universal-auth/consent","/mcp-universal-auth/token","/mcp-universal-auth/revoke"):
                ct=vals(b"content-type")
                if len(ct)!=1 or ct[0].split(";")[0].strip().lower()!="application/x-www-form-urlencoded":
                    raise ValueError
                raw=await body(receive)
                if path.endswith("/consent"):
                    if vals(b"origin")!=[self.origin]:
                        raise PairingRefusal("origin")
                    cookies=[part.strip().partition("=") for v in vals(b"cookie") for part in v.split(";")]
                    browser=[v for k,_,v in cookies if k==COOKIE]
                    if len(browser)!=1:
                        raise PairingRefusal("cookie")
                    p=fields(raw,("request","pair"))
                    response=Response(status_code=302,headers={**NO_CACHE,"Location":
                        self.confirm(p["request"],p["pair"],browser[0])})
                    response.delete_cookie(COOKIE,path="/",secure=True,httponly=True,samesite="lax")
                elif path.endswith("/token"):
                    p=fields(raw,("grant_type","client_id","resource"),("redirect_uri","code","code_verifier","refresh_token","scope"))
                    common={"grant_type","client_id","resource"}
                    if ((p["grant_type"]=="authorization_code" and set(p)!=common|{"code","code_verifier","redirect_uri"})
                        or (p["grant_type"]=="refresh_token" and set(p)-{"scope"}!=common|{"refresh_token"})):
                        raise ValueError
                    response=JSONResponse(self.token(p),headers=NO_CACHE)
                else:
                    self.revoke(fields(raw,("client_id","token"),("token_type_hint",)))
                    response=Response(status_code=200,headers=NO_CACHE)
            else:
                response=JSONResponse({"error":"not_found"},status_code=404,headers=NO_CACHE)
        except (ValueError, KeyError, UnicodeError, sqlite3.Error) as exc:
            if path.endswith("/consent") and method=="POST":
                # Closed set of categories: never log request, header, cookie,
                # state, code, token, exception text or user-supplied material.
                reason=str(exc) if isinstance(exc,PairingRefusal) else "request"
                if reason not in {"origin","cookie","request_or_cookie","browser_binding","pairing_code","already_used"}:
                    reason="request"
                LOG.warning("FR_UNIVERSAL_PAIRING_DENIED=%s",reason)
                guidance={
                    "origin":"A origem da janela não foi validada. Abra o conector no ChatGPT novamente.",
                    "cookie":"A sessão do navegador não foi validada. Reabra o conector no ChatGPT.",
                    "browser_binding":"Esta janela não corresponde à solicitação ativa. Reabra o conector no ChatGPT.",
                    "request_or_cookie":"A sessão do navegador não foi validada. Reabra o conector no ChatGPT.",
                    "pairing_code":"O código não foi aceito. Confira o arquivo local.",
                    "already_used":"O pareamento já foi concluído com este código.",
                    "request":"Não foi possível validar a solicitação."
                }[reason]
                response=HTMLResponse("<h1>Pareamento não autorizado</h1><p>"+guidance+"</p><p>O código local não vence por tempo; fica inválido apenas após uma conexão concluída.</p>",
                    status_code=400,headers={**NO_CACHE,"Content-Security-Policy":"default-src 'none'; frame-ancestors 'none'"})
            else:
                response=JSONResponse({"error":"invalid_grant" if path.endswith("/token") else "invalid_request"},
                                      status_code=400,headers=NO_CACHE)
        await response(scope,receive,send)
