"""Public issuer is a separate HTTP server; never shares the private handler."""
import collections
import re
import secrets
import threading
import time
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from issuance import RateLimited, SESSION
from checkin import NotConfirmed, Rejected

COOKIE="umdoislab_wallet_session"
LINK=re.compile(r"https://pay\.google\.com/gp/v/save/[A-Za-z0-9_.-]+")

def handler(app, clock=time.monotonic):
    lock=threading.Lock(); requests=collections.deque(); concurrent=threading.BoundedSemaphore(2)
    class Public(BaseHTTPRequestHandler):
        def log_message(self,*_): pass
        def setup(self):
            super().setup(); self.connection.settimeout(10)
        def reply(self, code, body=b"", *, location=None, session=None):
            self.send_response(code)
            self.send_header("Cache-Control","no-store, private")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'")
            self.send_header("Content-Type","text/plain; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            if location: self.send_header("Location",location)
            if session: self.send_header("Set-Cookie",f"{COOKIE}={session}; Path=/; Max-Age=31536000; Secure; HttpOnly; SameSite=Lax")
            self.end_headers()
            if body:self.wfile.write(body)
        def do_GET(self):
            if self.path not in ("/wallet/emitir","/emitir","/wallet/emitir?iniciar=1","/emitir?iniciar=1"):
                return self.reply(404)
            # Do not create objects for explicit browser prefetches.
            if "prefetch" in (self.headers.get("Purpose","")+" "+self.headers.get("Sec-Purpose","")).lower():
                return self.reply(204)
            with lock:
                now=clock()
                while requests and requests[0]<=now-60:requests.popleft()
                if len(requests)>=60:return self.reply(429,b"Tente novamente em instantes.")
                requests.append(now)
            if not concurrent.acquire(blocking=False):return self.reply(429,b"Tente novamente em instantes.")
            session=None
            try:
                cookie=SimpleCookie()
                try:cookie.load(self.headers.get("Cookie","")[:4096])
                except CookieError:pass
                value=cookie.get(COOKIE)
                valid=bool(value and SESSION.fullmatch(value.value))
                session=value.value if valid else secrets.token_hex(32)
                if not valid and "?" not in self.path:
                    # Establish the cookie before any object creation so a
                    # disconnected client can safely repeat the same click.
                    return self.reply(303,location=self.path+"?iniciar=1",session=session)
                link=app.issue_individual(session)
                if not isinstance(link,str) or not LINK.fullmatch(link) or len(link)>8192:
                    raise NotConfirmed("Link inesperado.")
                self.reply(303,location=link,session=session)
            except RateLimited:self.reply(429,b"Muitas emissoes. Tente novamente em instantes.",session=session)
            except (NotConfirmed,Rejected):self.reply(503,b"Cartao temporariamente indisponivel. Tente novamente.",session=session)
            except Exception:self.reply(503,b"Cartao temporariamente indisponivel. Tente novamente.",session=session)
            finally: concurrent.release()
        def do_POST(self):self.reply(405)
        def do_HEAD(self):self.reply(405)
    return Public

def start(app, port):
    httpd=ThreadingHTTPServer(("0.0.0.0",port),handler(app))
    threading.Thread(target=httpd.serve_forever,daemon=True).start()
    return httpd
