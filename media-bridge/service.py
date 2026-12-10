"""Restricted FileBrowser Quantum bridge for the Umdoislab working copy.

The bridge never mounts the media filesystem. It talks to FileBrowser's REST API
using a dedicated, non-admin API token whose account scope is checked at startup.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import sqlite3
import stat
import contextlib
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler


class BridgeError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def safe_relative_path(value: object) -> str:
    """Accept a relative path inside the FileBrowser user's scoped root only."""
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise BridgeError("Caminho inválido")
    if "\x00" in value or "\\" in value or value.startswith("/"):
        raise BridgeError("Use caminho relativo à raiz autorizada")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise BridgeError("Caminho contém segmento inválido")
    if any(part.startswith(".") for part in parts):
        raise BridgeError("Caminhos ocultos não são permitidos pela ponte")
    return "/".join(parts)


def api_path(relative: str) -> str:
    return "/" + safe_relative_path(relative)

IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff",
    ".heic", ".heif", ".avif", ".dng", ".raw", ".cr2", ".cr3", ".nef",
    ".arw", ".orf", ".rw2", ".raf", ".pef", ".srw", ".3fr", ".fff",
    ".iiq", ".k25", ".kdc", ".dcr", ".erf", ".mef", ".mos", ".mrw",
    ".nrw", ".rwl", ".x3f",
}


def is_image_path(path: str) -> bool:
    """Keep video, audio, documents and other non-photo assets out of Tinder."""
    return os.path.splitext(path)[1].lower() in IMAGE_EXTENSIONS


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise BridgeError("Redirecionamento recusado", 502)


class FileBrowserClient:
    def __init__(self, base_url: str, token: str, source: str = "default", timeout: int = 30):
        parsed = urlsplit(base_url)
        if (parsed.scheme != "http" or
                parsed.hostname != "db21ed7f-filebrowser-quantum" or
                parsed.port != 8072 or parsed.username or parsed.password):
            raise ValueError("FILEBROWSER_URL deve apontar somente para o FileBrowser interno conhecido na porta interna 8072")
        if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            raise ValueError("FILEBROWSER_URL não pode conter caminho, query ou fragmento")
        if not token or len(token) < 32:
            raise ValueError("Token API do FileBrowser ausente ou inválido")
        if not source or not source.replace("_", "").isalnum():
            raise ValueError("Fonte FileBrowser inválida")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.source = source
        self.timeout = timeout
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.bootstrap_opener = build_opener(ProxyHandler({}))
        self.base_path = ""

    def discover_base_path(self):
        """Discover the current Supervisor Ingress prefix without Supervisor API access."""
        req = Request(self.base_url + "/", headers={"Accept": "text/html"}, method="GET")
        final_url = ""
        try:
            with self.bootstrap_opener.open(req, timeout=self.timeout) as response:
                final_url = response.geturl()
        except HTTPError as exc:
            status = exc.code
            final_url = exc.geturl()
            exc.close()
            if status not in (401, 403):
                raise BridgeError("Não foi possível descobrir o prefixo Ingress do FileBrowser", 502) from None
        except (URLError, TimeoutError, OSError):
            raise BridgeError("FileBrowser indisponível durante descoberta do prefixo Ingress", 502) from None
        parsed = urlsplit(final_url)
        if parsed.scheme != "http" or parsed.hostname != "db21ed7f-filebrowser-quantum" or parsed.port != 8072:
            raise BridgeError("Redirecionamento Ingress do FileBrowser apontou para destino inesperado", 502)
        parts = [part for part in parsed.path.split("/") if part]
        if (len(parts) < 3 or parts[0] != "api" or parts[1] != "hassio_ingress" or
                len(parts[2]) < 24 or not all(ch.isalnum() or ch in "-_" for ch in parts[2])):
            raise BridgeError("Prefixo Ingress do FileBrowser inválido ou ausente", 502)
        self.base_path = "/api/hassio_ingress/" + parts[2]
        return self.base_path

    def _api_url(self, route: str, query=None):
        if not self.base_path:
            raise BridgeError("Prefixo Ingress do FileBrowser ainda não foi descoberto", 503)
        url = self.base_url + self.base_path + route
        if query:
            url += "?" + urlencode(query, doseq=True)
        return url

    def request(self, method: str, route: str, *, query=None, body=None):
        if not route.startswith("/api/") or "://" in route:
            raise BridgeError("Rota interna não permitida", 400)
        url = self._api_url(route, query)
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Authorization": "Bearer " + self.token, "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
                if len(raw) > 2 * 1024 * 1024:
                    raise BridgeError("Resposta FileBrowser excedeu o limite", 502)
                if not raw:
                    return {}
                try:
                    return json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise BridgeError("Resposta JSON inválida do FileBrowser", 502) from None
        except HTTPError as exc:
            status = exc.code
            exc.close()
            if status in (401, 403):
                raise BridgeError("FileBrowser recusou a identidade técnica ou o escopo", 502) from None
            if status == 404:
                raise BridgeError("Recurso não encontrado", 404) from None
            if status == 409:
                raise BridgeError("Conflito: o destino já existe ou a operação não é permitida", 409) from None
            raise BridgeError("Falha na API FileBrowser (HTTP %d)" % status, 502) from None
        except (URLError, TimeoutError, OSError):
            raise BridgeError("FileBrowser indisponível", 502) from None

    def verify_identity(self, username: str, expected_scope: str):
        user = self.request("GET", "/api/users", query={"username": "self"})
        if not isinstance(user, dict) or user.get("username") != username:
            raise BridgeError("Identidade técnica não corresponde ao usuário configurado", 503)
        global_permissions = user.get("permissions") or {}
        if (global_permissions.get("admin") is not False or
                global_permissions.get("api") is not True or
                global_permissions.get("share") is not False or
                global_permissions.get("realtime") is not False):
            raise BridgeError("Permissões globais da identidade técnica fora da política", 503)
        scopes = user.get("scopes")
        if not isinstance(scopes, list) or len(scopes) != 1:
            raise BridgeError("A identidade técnica deve ter exatamente um escopo", 503)
        scope = scopes[0]
        perms = scope.get("permissions") or {}
        if scope.get("scope") != expected_scope:
            raise BridgeError("Escopo FileBrowser não corresponde à cópia autorizada", 503)
        scope_parts = expected_scope.split("/") if isinstance(expected_scope, str) else []
        if (len(scope_parts) < 3 or scope_parts[0] != "" or scope_parts[1] != "MIDIAS2" or
                any(part in ("", ".", "..") for part in scope_parts[2:])):
            raise BridgeError("Escopo esperado deve ser uma pasta específica dentro de MIDIAS2", 503)
        if (perms.get("view") is not True or perms.get("download") is not True or
                perms.get("modify") is not True or perms.get("create") is not True or
                perms.get("delete") is not True):
            raise BridgeError("Permissões por escopo fora da política (delete deve estar true)", 503)
        return {"username": username, "scope": expected_scope, "delete": True}

    def list_items(self, path: str):
        return self.request("GET", "/api/resources/items",
                            query={"path": api_path(path) if path else "/", "source": self.source})


    def search(self, path: str, query: str, limit: int = 1000, newer_than=None, older_than=None):
        if not isinstance(query, str) or len(query.strip()) < 3 or len(query) > 256:
            raise BridgeError("Consulta de busca inválida")
        if type(limit) is not int or limit < 1 or limit > 1000:
            raise BridgeError("Limite de busca deve estar entre 1 e 1000")
        path = safe_relative_path(path) if path else ""
        scope_path = "/" + path if path else "/"
        query_params = {
            "query": query.strip(),
            "scope": self.source + ":" + scope_path,
            "limit": limit,
        }
        for name, value in (("newerThan", newer_than), ("olderThan", older_than)):
            if value is not None:
                if type(value) is not int or value < 0:
                    raise BridgeError("Filtro de data inválido")
                query_params[name] = value
        return self.request("GET", "/api/tools/search", query=query_params)

    def metadata(self, path: str):
        return self.request("GET", "/api/resources",
                            query={"path": api_path(path) if path else "/", "source": self.source})

    def create_folder(self, path: str):
        return self.request("POST", "/api/resources",
                            query={"path": api_path(path), "source": self.source, "isDir": "true"})

    def preview(self, path: str, size: str = "small"):
        if size not in ("small", "large"):
            raise BridgeError("Tamanho de preview inválido")
        url = self._api_url("/api/resources/preview", {
            "path": api_path(path), "size": size, "source": self.source})
        req = Request(url, headers={"Authorization": "Bearer " + self.token,
                                    "Accept": "image/jpeg,image/png"}, method="GET")
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                mime = response.headers.get_content_type()
                if mime not in ("image/jpeg", "image/png"):
                    raise BridgeError("FileBrowser retornou formato de preview não permitido", 502)
                raw = response.read(5 * 1024 * 1024 + 1)
                if not raw or len(raw) > 5 * 1024 * 1024:
                    raise BridgeError("Preview vazio ou excede 5 MiB", 502)
                return mime, raw
        except HTTPError as exc:
            status = exc.code
            exc.close()
            raise BridgeError("Preview não disponível (HTTP %d)" % status, 502) from None
        except (URLError, TimeoutError, OSError):
            raise BridgeError("FileBrowser indisponível para preview", 502) from None

    @contextlib.contextmanager
    def _video_response(self, path, start, end):
        """Open the authenticated download endpoint, never the disk mount."""
        url = self._api_url("/api/resources/download", {"source": self.source, "file": api_path(path)})
        req = Request(url, headers={"Authorization": "Bearer " + self.token,
                                    "Accept": "application/octet-stream",
                                    "Accept-Encoding": "identity",
                                    "Range": "bytes=%d-%d" % (start, end)}, method="GET")
        try:
            response = self.opener.open(req, timeout=self.timeout)
        except HTTPError as exc:
            status = exc.code
            exc.close()
            raise BridgeError("Download FileBrowser recusado (HTTP %d)" % status, 404 if status == 404 else 502) from None
        except (URLError, TimeoutError, OSError):
            raise BridgeError("FileBrowser indisponível para reprodução", 502) from None
        with response:
            mime = response.headers.get_content_type()
            if not (mime.startswith("video/") or mime == "application/octet-stream"):
                raise BridgeError("Resposta não é um arquivo de vídeo", 502)
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise BridgeError("Codificação inesperada no download", 502)
            yield response

    def video_length(self, path):
        """Probe the actual HTTP representation, not a cached/indexed metadata size."""
        import re
        with self._video_response(path, 0, 0) as response:
            value = response.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,19}", value):
                raise BridgeError("Comprimento do vídeo não confirmado", 502)
            if response.status == 206:
                match = re.fullmatch(r"bytes 0-0/([0-9]{1,19})",
                                     response.headers.get("Content-Range", ""), re.IGNORECASE)
                if not match or value != "1" or int(match.group(1)) <= 0 or len(response.read(1)) != 1:
                    raise BridgeError("Sondagem parcial inválida na origem", 502)
                return int(match.group(1))
            if response.status == 200 and not response.headers.get("Content-Range") and int(value) > 0:
                # A server ignoring Range can still report its full length.
                # Close immediately; do not download the entire file to get size.
                return int(value)
            raise BridgeError("Tamanho lógico do vídeo não confirmado", 502)

    @contextlib.contextmanager
    def video_stream(self, path, start, end, length):
        """Check the requested interval against the probed representation."""
        with self._video_response(path, start, end) as response:
            expected = end - start + 1
            if response.status == 206:
                if response.headers.get("Content-Range", "").lower() != "bytes %d-%d/%d" % (start, end, length):
                    raise BridgeError("Intervalo divergente na origem", 502)
                if response.headers.get("Content-Length") != str(expected):
                    raise BridgeError("Comprimento parcial divergente", 502)
            elif response.status == 200:
                if response.headers.get("Content-Range") or response.headers.get("Content-Length") != str(length):
                    raise BridgeError("Comprimento do download divergente da sondagem", 409)
                # Some versions ignore Range. Stream and discard the prefix without
                # writing to disk, never send incorrect bytes as a partial response.
                remaining = start
                while remaining:
                    chunk = response.read(min(remaining, 262144))
                    if not chunk:
                        raise BridgeError("Download incompleto antes do intervalo", 502)
                    remaining -= len(chunk)
            else:
                raise BridgeError("Status de download inesperado", 502)
            yield response

    @contextlib.contextmanager
    def original_photo_stream(self, path, mime):
        """Stream the unchanged representation using the existing scoped account."""
        url = self._api_url("/api/resources/download", {
            "source": self.source, "file": api_path(path)})
        req = Request(url, headers={"Authorization": "Bearer " + self.token,
                                    "Accept": "application/octet-stream",
                                    "Accept-Encoding": "identity"}, method="GET")
        try:
            response = self.opener.open(req, timeout=self.timeout)
        except HTTPError as exc:
            status = exc.code
            exc.close()
            raise BridgeError("Download FileBrowser recusado (HTTP %d)" % status,
                              404 if status == 404 else 502) from None
        except (URLError, TimeoutError, OSError):
            raise BridgeError("FileBrowser indisponível para download", 502) from None
        with response:
            import re
            length = response.headers.get("Content-Length", "")
            if (response.status != 200 or response.headers.get("Content-Range") or
                    response.headers.get("Content-Encoding", "identity").lower() != "identity" or
                    response.headers.get_content_type() not in (mime, "application/octet-stream") or
                    not re.fullmatch(r"[0-9]{1,19}", length) or int(length) <= 0):
                raise BridgeError("Representação original não confirmada", 502)
            yield response, int(length)

    def sha256(self, path: str):
        """Stream a file through FileBrowser's authenticated download API and hash it."""
        url = self._api_url("/api/resources/download", {
            "source": self.source, "file": api_path(path)})
        req = Request(url, headers={"Authorization": "Bearer " + self.token,
                                    "Accept": "application/octet-stream"}, method="GET")
        digest = hashlib.sha256()
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
        except HTTPError as exc:
            status = exc.code
            exc.close()
            if status == 404:
                raise BridgeError("Arquivo não encontrado para cálculo SHA-256", 404) from None
            if status in (401, 403):
                raise BridgeError("FileBrowser recusou leitura para cálculo SHA-256", 502) from None
            raise BridgeError("Falha no download para SHA-256 (HTTP %d)" % status, 502) from None
        except (URLError, TimeoutError, OSError):
            raise BridgeError("FileBrowser indisponível durante cálculo SHA-256", 502) from None
        return digest.hexdigest()

    def move(self, source_path: str, destination_path: str):
        body = {"action": "move", "overwrite": False, "rename": False,
                "items": [{"fromSource": self.source, "fromPath": api_path(source_path),
                           "toSource": self.source, "toPath": api_path(destination_path)}]}
        return self.request("PATCH", "/api/resources", body=body)

    def delete_resource(self, path: str):
        """Delete one resource through the authenticated Quantum API."""
        return self.request("DELETE", "/api/resources",
                            query={"path": api_path(path), "source": self.source})


class AuditLog:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()

    def write(self, event: dict):
        record = dict(event)
        record["at"] = datetime.now(timezone.utc).isoformat()
        line = json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with self.lock:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.fchmod(fd, 0o600)
                payload = line.encode("utf-8")
                offset = 0
                while offset < len(payload):
                    offset += os.write(fd, payload[offset:])
                os.fsync(fd)
            finally:
                os.close(fd)


class MediaBridge:
    def __init__(self, client: FileBrowserClient, audit: AuditLog,
                 expected_scope: str, expected_username: str):
        self.client = client
        self.audit = audit
        self.expected_scope = expected_scope
        self.expected_username = expected_username

    def _verify_write_scope(self):
        self.client.verify_identity(self.expected_username, self.expected_scope)

    @staticmethod
    def _require_complete_move(result):
        if (not isinstance(result, dict) or result.get("failed") or
                not isinstance(result.get("succeeded"), list) or len(result["succeeded"]) != 1):
            raise BridgeError("FileBrowser não confirmou exatamente uma movimentação concluída", 502)
        return result

    def _file_sha256(self, path: str):
        metadata = self.client.metadata(path)
        if not isinstance(metadata, dict) or metadata.get("type") == "directory":
            raise BridgeError("A ponte só move arquivos individuais nesta versão; pastas não são aceitas")
        return self.client.sha256(path)

    def _move_verified(self, source: str, destination: str, before_hash: str | None = None):
        if before_hash is None:
            before_hash = self._file_sha256(source)
        receipt = self._require_complete_move(self.client.move(source, destination))
        after_hash = self.client.sha256(destination)
        if not hmac.compare_digest(before_hash, after_hash):
            raise BridgeError("SHA-256 divergente após movimentação; arquivo mantido no destino para inspeção", 502)
        return receipt, before_hash

    def list(self, path: str = ""):
        if path:
            path = safe_relative_path(path)
        return self.client.list_items(path)

    def tinder_images(self, videos_only=False):
        """Enumerate photos by default; video inventory is a separate read-only projection."""
        roots = ("Fotos de 2023", "Fotos de 2024", "Fotos de 2025", "Fotos de 2026")
        images = []
        visited = set()
        counts = {}
        def walk(folder, depth=0):
            if folder in visited:
                return
            if depth > 5:
                raise BridgeError("Estrutura de pastas excede profundidade segura")
            visited.add(folder)
            listing = self.client.list_items(folder)
            files = listing.get("files", []) if isinstance(listing, dict) else []
            subfolders = listing.get("folders", []) if isinstance(listing, dict) else []
            found = []
            for item in files:
                name = item if isinstance(item, str) else item.get("name", item.get("file", ""))
                if not isinstance(name, str) or not name:
                    continue
                relative = safe_relative_path(folder + "/" + name)
                if (is_video_path(relative) if videos_only else is_image_path(relative)):
                    found.append(relative)
            images.extend(found)
            for item in subfolders:
                name = item if isinstance(item, str) else item.get("name", item.get("path", ""))
                if isinstance(name, str) and name:
                    child = name.lstrip("/") if name.startswith(folder + "/") else folder + "/" + name.lstrip("/")
                    walk(safe_relative_path(child), depth + 1)
            counts[folder] = counts.get(folder, 0) + len(found)
        for root in roots:
            walk(root)
        return {"paths": sorted(set(images)),
                "counts": {root: sum(v for k, v in counts.items() if k == root or k.startswith(root + "/")) for root in roots}}


    def search(self, path: str = "", query: str = "type:image", limit: int = 1000,
               newer_than=None, older_than=None):
        path = safe_relative_path(path) if path else ""
        if not isinstance(query, str) or len(query.strip()) < 3 or len(query) > 256:
            raise BridgeError("Consulta de busca inválida")
        if type(limit) is not int or limit < 1 or limit > 1000:
            raise BridgeError("Limite de busca deve estar entre 1 e 1000")
        for value in (newer_than, older_than):
            if value is not None and (type(value) is not int or value < 0):
                raise BridgeError("Filtro de data inválido")
        return self.client.search(path, query, limit, newer_than, older_than)

    def inspect(self, path: str):
        path = safe_relative_path(path)
        return self.client.metadata(path)

    def create_folder(self, path: str, *, apply=False, confirmation=None):
        if type(apply) is not bool:
            raise BridgeError("apply deve ser booleano")
        path = safe_relative_path(path)
        if not apply:
            return {"dry_run": True, "action": "create_folder", "path": path}
        if confirmation != "CRIAR_PASTA":
            raise BridgeError("Confirmação explícita CRIAR_PASTA obrigatória", 403)
        self._verify_write_scope()
        operation_id = uuid.uuid4().hex
        event = {"operation_id": operation_id, "action": "create_folder", "path": path}
        self.audit.write({**event, "result": "started"})
        try:
            result = self.client.create_folder(path)
        except Exception:
            self.audit.write({**event, "result": "failed"})
            raise
        self.audit.write({**event, "result": "success"})
        return {"dry_run": False, "operation_id": operation_id, "result": result}

    def move(self, source: str, destination: str, *, apply=False, confirmation=None):
        if type(apply) is not bool:
            raise BridgeError("apply deve ser booleano")
        source = safe_relative_path(source)
        destination = safe_relative_path(destination)
        if source == destination or destination.startswith(source + "/"):
            raise BridgeError("Destino inválido: origem e destino se sobrepõem")
        plan = {"operation_id": uuid.uuid4().hex, "action": "move",
                "source": source, "destination": destination}
        if not apply:
            return {"dry_run": True, **plan}
        if confirmation != "MOVER":
            raise BridgeError("Confirmação explícita MOVER obrigatória", 403)
        self._verify_write_scope()
        self.audit.write({**plan, "result": "started"})
        try:
            result, file_hash = self._move_verified(source, destination)
        except Exception:
            self.audit.write({**plan, "result": "failed"})
            raise
        self.audit.write({**plan, "sha256": file_hash, "result": "success"})
        return {"dry_run": False, "result": result, "sha256": file_hash, **plan}

    def quarantine(self, path: str, *, apply=False, confirmation=None):
        if type(apply) is not bool:
            raise BridgeError("apply deve ser booleano")
        path = safe_relative_path(path)
        operation_id = uuid.uuid4().hex
        destination = "_QUARENTENA/" + operation_id + "/" + path.rsplit("/", 1)[-1]
        plan = {"action": "quarantine", "source": path, "destination": destination,
                "operation_id": operation_id}
        if not apply:
            return {"dry_run": True, **plan}
        if confirmation != "QUARENTENA":
            raise BridgeError("Confirmação explícita QUARENTENA obrigatória", 403)
        self._verify_write_scope()
        self.audit.write({**plan, "result": "started"})
        parent = "_QUARENTENA/" + operation_id
        try:
            before_hash = self._file_sha256(path)
            try:
                root_info = self.client.metadata("_QUARENTENA")
                if root_info.get("type") != "directory":
                    raise BridgeError("A raiz de quarentena existe, mas não é diretório", 409)
            except BridgeError as exc:
                if exc.status != 404:
                    raise
                self.client.create_folder("_QUARENTENA")
            self.client.create_folder(parent)
            result, file_hash = self._move_verified(path, destination, before_hash=before_hash)
        except Exception:
            self.audit.write({**plan, "result": "failed"})
            raise
        self.audit.write({**plan, "sha256": file_hash, "result": "success"})
        return {"dry_run": False, "result": result, "sha256": file_hash, **plan}

    @staticmethod
    def _quarantine_file_path(path: str):
        path = safe_relative_path(path)
        parts = path.split("/")
        if len(parts) != 3 or parts[0] != "_QUARENTENA":
            raise BridgeError("A exclusão só aceita arquivos diretamente dentro de uma quarentena identificada")
        try:
            operation_id = uuid.UUID(parts[1])
        except (ValueError, AttributeError):
            raise BridgeError("Identificador de quarentena inválido") from None
        if operation_id.hex != parts[1].lower() or not parts[2]:
            raise BridgeError("Caminho de quarentena inválido")
        return path

    def purge_quarantined_file(self, path: str, *, apply=False, confirmation=None, expected_sha256=None):
        """Permanently remove one file already isolated in its operation quarantine."""
        if type(apply) is not bool:
            raise BridgeError("apply deve ser booleano")
        path = self._quarantine_file_path(path)
        plan = {"operation_id": uuid.uuid4().hex, "action": "purge_quarantined_file",
                "path": path}
        if not apply:
            return {"dry_run": True, **plan}
        if confirmation != "PURGAR_QUARENTENA":
            raise BridgeError("Confirmação explícita PURGAR_QUARENTENA obrigatória", 403)
        self._verify_write_scope()
        self.audit.write({**plan, "result": "started"})
        try:
            metadata = self.client.metadata(path)
            if not isinstance(metadata, dict) or metadata.get("type") == "directory":
                raise BridgeError("A purga aceita somente arquivos individuais em quarentena")
            file_hash = self.client.sha256(path)
            if expected_sha256 is not None and not hmac.compare_digest(file_hash, expected_sha256):
                raise BridgeError("SHA-256 divergente antes da purga; arquivo preservado", 409)
            self.client.delete_resource(path)
            try:
                self.client.metadata(path)
            except BridgeError as exc:
                if exc.status != 404:
                    raise
            else:
                raise BridgeError("FileBrowser não confirmou a remoção do arquivo", 502)
        except Exception:
            self.audit.write({**plan, "result": "failed"})
            raise
        self.audit.write({**plan, "sha256": file_hash, "result": "success"})
        return {"dry_run": False, "sha256": file_hash, **plan}




class N8nManifestClient:
    """Authenticated bridge to the n8n manifest API; the browser never sees its key."""
    def __init__(self, api_key: str, base_url: str = "http://a0d7b954-n8n:5678/webhook"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def request(self, endpoint: str, method: str = "GET", payload=None, source: str | None = None):
        if endpoint not in ("umdoislab-galeria-sugestoes", "umdoislab-galeria-decisao"):
            raise BridgeError("Endpoint do manifesto não permitido", 404)
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        # The bridge key stays server-side. The n8n webhook validates this
        # header; it is never exposed to the browser or included in URLs.
        headers = {"Accept": "application/json", "X-Bridge-Key": self.api_key}
        # X-Hass-Source is an HA proxy assertion, not an identity header for
        # n8n. Never forward the browser/Ingress source marker across services.
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = Request(self.base_url + "/" + endpoint, data=data, headers=headers, method=method)
        opener = build_opener(ProxyHandler({}), NoRedirect())
        try:
            with opener.open(req, timeout=30) as response:
                raw = response.read(8 * 1024 * 1024 + 1)
                status = response.status
        except HTTPError as exc:
            raw = exc.read(65536)
            try:
                detail = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                detail = {}
            error = detail.get("error") if isinstance(detail, dict) else None
            if isinstance(error, dict):
                message = error.get("message") or error.get("code")
            else:
                message = detail.get("message") or error or detail.get("code")
            if not message:
                message = raw.decode("utf-8", "replace").strip() or "resposta sem detalhe"
            raise BridgeError(("Falha na API do manifesto (HTTP %d): %s" % (exc.code, str(message)))[:240], exc.code)
        except (URLError, TimeoutError, OSError) as exc:
            raise BridgeError("Não foi possível conectar ao n8n para acessar o manifesto", 502) from exc
        if len(raw) > 8 * 1024 * 1024:
            raise BridgeError("Resposta do manifesto excede 8 MiB", 502)
        if status < 200 or status >= 300:
            raise BridgeError("Resposta HTTP inválida da API do manifesto", status)
        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BridgeError("Resposta JSON inválida da API do manifesto", 502) from exc
        if not isinstance(result, dict):
            raise BridgeError("Formato inválido da API do manifesto", 502)
        return result

    def suggestions(self, source: str | None = None):
        return self.request("umdoislab-galeria-sugestoes", "GET", source=source)

    def save_decision(self, payload, source: str | None = None):
        return self.request("umdoislab-galeria-decisao", "POST", payload, source=source)


class ReviewStore:
    """Append-only human decisions; source photos are never changed."""
    ALLOWED = {"NAO_INTERESSA", "UM_DOIS_LAB_PRODUTOS", "UM_DOIS_LAB_INSTITUCIONAL"}
    GROUPS = set()

    def __init__(self, path: str = "/data/reviews.jsonl"):
        self.path = path
        self.lock = threading.Lock()

    def list_latest(self):
        latest = {}
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                for line in handle:
                    try:
                        item = json.loads(line)
                        if isinstance(item, dict) and isinstance(item.get("path"), str):
                            latest[item["path"]] = item
                    except json.JSONDecodeError:
                        continue
        except FileNotFoundError:
            pass
        return latest

    def save(self, path: str, relevance_class: str, top_group=None, *, phase_one=False):
        path = safe_relative_path(path)
        if relevance_class not in self.ALLOWED:
            raise BridgeError("Classificação de relevância inválida")
        if top_group is not None:
            raise BridgeError("A classificação manual não utiliza grupos adicionais")
        event = {"path": path, "relevance_class": relevance_class,
                 "top_group": top_group, "updated_at": datetime.now(timezone.utc).isoformat()}
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with self.lock:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.fchmod(fd, 0o600)
                payload = (json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
                offset = 0
                while offset < len(payload):
                    offset += os.write(fd, payload[offset:])
                os.fsync(fd)
            finally:
                os.close(fd)
        return event

    def reset(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with self.lock:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.fchmod(fd, 0o600)
                os.fsync(fd)
            finally:
                os.close(fd)
        return {"ok": True, "cleared": True}


class ProductReviewStore(ReviewStore):
    """Second classification dimension; never overwrites triage."""
    ALLOWED = {"KITS", "DICHAVADORES", "CAPAS_ISQUEIROS", "CASES_MOCOS",
               "PORTA_BECK_SLICK", "OUTROS_PRODUTOS"}


class SelectiveCleanup:
    """Exact server-generated plan; one verified photo per request."""
    def __init__(self, bridge, reviews, inventory):
        self.bridge, self.reviews, self.inventory = bridge, reviews, inventory
        self.plan = None

    @staticmethod
    def image_metadata(bridge, path):
        path = safe_relative_path(path)
        if path.split("/", 1)[0] not in LocalInventoryStore.ROOTS or not is_image_path(path):
            raise BridgeError("Arquivo fora do escopo anual", 409)
        meta = bridge.inspect(path)
        if not isinstance(meta, dict) or not str(meta.get("type", "")).lower().startswith("image/"):
            raise BridgeError("Arquivo não confirmado como fotografia", 415)
        return meta

    def pending_plan(self):
        paths = self.inventory.refresh(self.bridge)["paths"]
        latest = self.reviews.list_latest()
        pending = [p for p in paths if p not in latest]
        return {"paths": pending, "count": len(pending),
                "digest": hashlib.sha256(json.dumps(pending, ensure_ascii=False).encode()).hexdigest()}

    def mark_pending(self, body):
        plan = self.pending_plan()
        if plan["count"] != 20 or body.get("digest") != plan["digest"] or body.get("confirmation") != "MARCAR 20":
            raise BridgeError("A fila mudou ou não contém exatamente as 20 fotos autorizadas", 409)
        for path in plan["paths"]:
            self.image_metadata(self.bridge, path)
        # Replace atomically with a byte-for-byte copy of prior events plus the
        # exact batch. No partial marking if a write fails before the rename.
        import tempfile
        parent = os.path.dirname(self.reviews.path) or "."
        os.makedirs(parent, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=parent, prefix=".pending-", delete=False) as out:
                tmp = out.name
                try:
                    with open(self.reviews.path, "rb") as old:
                        raw = old.read()
                        out.write(raw)
                        if raw and not raw.endswith(b"\n"):
                            out.write(b"\n")
                except FileNotFoundError:
                    pass
                for path in plan["paths"]:
                    event = {"path": path, "relevance_class": "NAO_INTERESSA",
                             "top_group": None, "updated_at": datetime.now(timezone.utc).isoformat()}
                    out.write((json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
                os.fchmod(out.fileno(), 0o600)
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, self.reviews.path)
        finally:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)
        return {"marked": 20}

    def prepare(self):
        self.bridge._verify_write_scope()
        paths = self.inventory.refresh(self.bridge)["paths"]
        latest = self.reviews.list_latest()
        selected = [p for p in paths if latest.get(p, {}).get("relevance_class") == "NAO_INTERESSA"]
        self.plan = {"id": uuid.uuid4().hex, "paths": selected, "index": 0, "bytes": 0,
                     "done": 0, "failed": False}
        return {"id": self.plan["id"], "count": len(selected), "paths": selected}

    def step(self, body):
        plan = self.plan
        if not plan or body.get("id") != plan["id"] or body.get("confirmation") != "EXCLUIR":
            raise BridgeError("Plano expirado ou confirmação inválida", 409)
        if plan["failed"]:
            raise BridgeError("Lote interrompido; confira a auditoria antes de gerar outro plano", 409)
        if type(body.get("index")) is not int or body["index"] != plan["index"]:
            raise BridgeError("Índice divergente; não repita a remoção", 409)
        if plan["index"] >= len(plan["paths"]):
            return {"done": plan["done"], "total": len(plan["paths"]), "bytes": plan["bytes"], "complete": True}
        path = plan["paths"][plan["index"]]
        destination = None
        try:
            latest = self.reviews.list_latest().get(path, {})
            if latest.get("relevance_class") != "NAO_INTERESSA":
                raise BridgeError("Classificação mudou; arquivo preservado", 409)
            meta = self.image_metadata(self.bridge, path)
            receipt = self.bridge.quarantine(path, apply=True, confirmation="QUARENTENA")
            destination = receipt["destination"]
            try:
                self.bridge.inspect(path)
            except BridgeError as exc:
                if exc.status != 404:
                    raise
            else:
                raise BridgeError("Origem ainda existe após movimentação", 502)
            self.bridge.purge_quarantined_file(destination, apply=True, confirmation="PURGAR_QUARENTENA", expected_sha256=receipt["sha256"])
            size = meta.get("size")
            if type(size) is int and size >= 0:
                plan["bytes"] += size
            plan["done"] += 1
            plan["index"] += 1
            return {"done": plan["done"], "total": len(plan["paths"]), "bytes": plan["bytes"],
                    "complete": plan["index"] == len(plan["paths"])}
        except Exception:
            plan["failed"] = True
            self.bridge.audit.write({"action": "selective_cleanup", "result": "failed",
                                     "source": path, "destination": destination, "plan_id": plan["id"]})
            raise BridgeError("Limpeza interrompida. Consulte a auditoria e a quarentena antes de repetir.", 409)


class LocalInventoryStore:
    """Local inventory snapshot generated only from the four approved annual folders."""
    ROOTS = ("Fotos de 2023", "Fotos de 2024", "Fotos de 2025", "Fotos de 2026")

    def __init__(self, path="/data/media_inventory.json"):
        self.path = path
        self.lock = threading.Lock()

    def refresh(self, bridge):
        scanned = bridge.tinder_images()
        value = {"source": "filebrowser_annual_folders", "roots": list(self.ROOTS),
                 "paths": scanned["paths"], "counts": scanned["counts"],
                 "total": len(scanned["paths"]),
                 "updated_at": datetime.now(timezone.utc).isoformat()}
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with self.lock:
            temporary = self.path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump(value, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        return value

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                value = json.load(handle)
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            return None
        if not isinstance(value, dict) or not isinstance(value.get("paths"), list):
            return None
        return value

class ManifestSnapshotStore:
    """Persistent read-only cache of the n8n-owned manifest for gallery rendering."""
    def __init__(self, path="/data/manifest.json"):
        self.path = path
        self.lock = threading.Lock()

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                value = json.load(handle)
        except FileNotFoundError:
            return {"items": [], "totalRows": 0, "totalAssets": 0,
                    "sync_status": "AWAITING_INITIAL_SYNC"}
        except (OSError, json.JSONDecodeError):
            return {"items": [], "totalRows": 0, "totalAssets": 0,
                    "sync_status": "CACHE_UNAVAILABLE"}
        if not isinstance(value, dict) or not isinstance(value.get("items"), list):
            return {"items": [], "totalRows": 0, "totalAssets": 0,
                    "sync_status": "CACHE_INVALID"}
        return value

    def save(self, payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise BridgeError("Manifesto inválido: items ausente", 400)
        if len(payload["items"]) > 2000:
            raise BridgeError("Manifesto excede 2000 fotografias", 413)
        clean_items = []
        seen = set()
        for item in payload["items"]:
            if not isinstance(item, dict):
                raise BridgeError("Registro do manifesto inválido", 400)
            path = item.get("asset_path")
            if not isinstance(path, str) or not path.startswith("/"):
                raise BridgeError("asset_path absoluto inválido", 400)
            safe_relative_path(path[1:])
            if path in seen:
                raise BridgeError("Manifesto contém asset_path duplicado", 409)
            seen.add(path)
            row_ids = item.get("row_ids", [])
            pending_ids = item.get("pending_row_ids", [])
            if (not isinstance(row_ids, list) or
                    any(type(v) is not int or v <= 0 for v in row_ids) or
                    not isinstance(pending_ids, list) or
                    any(type(v) is not int or v <= 0 for v in pending_ids)):
                raise BridgeError("IDs do manifesto inválidos", 400)
            clean_items.append(item)
        value = {
            "items": clean_items,
            "totalRows": int(payload.get("totalRows", 0)),
            "totalAssets": int(payload.get("totalAssets", len(clean_items))),
            "synced_at": datetime.now(timezone.utc).isoformat(),
            "sync_status": "SYNCED",
        }
        raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) > 8 * 1024 * 1024:
            raise BridgeError("Manifesto excede 8 MiB", 413)
        parent = os.path.dirname(self.path) or "."
        os.makedirs(parent, exist_ok=True)
        tmp = self.path + ".tmp"
        with self.lock:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.fchmod(fd, 0o600)
                offset = 0
                while offset < len(raw):
                    offset += os.write(fd, raw[offset:])
                os.fsync(fd)
            finally:
                os.close(fd)
            os.replace(tmp, self.path)
            try:
                dir_fd = os.open(parent, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            except OSError:
                pass
        return {"ok": True, "totalRows": value["totalRows"],
                "totalAssets": value["totalAssets"], "synced_at": value["synced_at"]}


class DecisionQueue:
    """Durable append-only queue; n8n remains the authoritative manifest writer."""
    ALLOWED = {"1-2_LAB", "NAO_INTERESSA", "REVISAR"}

    def __init__(self, path="/data/decisions.jsonl"):
        self.path = path
        self.lock = threading.Lock()

    def _events(self):
        events = []
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                for line in handle:
                    try:
                        item = json.loads(line)
                        if isinstance(item, dict) and item.get("decision_id"):
                            events.append(item)
                    except json.JSONDecodeError:
                        continue
        except FileNotFoundError:
            pass
        return events

    def _latest(self):
        latest = {}
        for event in self._events():
            latest[event["decision_id"]] = event
        return latest

    def _append(self, event):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        line = (json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.fchmod(fd, 0o600)
            offset = 0
            while offset < len(line):
                offset += os.write(fd, line[offset:])
            os.fsync(fd)
        finally:
            os.close(fd)

    def enqueue(self, asset_path, row_ids, decision, notes=""):
        if decision not in self.ALLOWED:
            raise BridgeError("Decisão humana inválida", 400)
        if not isinstance(asset_path, str) or not asset_path.startswith("/"):
            raise BridgeError("Caminho absoluto inválido", 400)
        safe_relative_path(asset_path[1:])
        if not isinstance(row_ids, list) or not 1 <= len(row_ids) <= 50:
            raise BridgeError("IDs de revisão ausentes ou fora do limite", 400)
        if any(type(v) is not int or v <= 0 for v in row_ids):
            raise BridgeError("IDs de revisão inválidos", 400)
        row_ids = sorted(set(row_ids))
        with self.lock:
            latest = self._latest()
            for item in latest.values():
                if item.get("asset_path") == asset_path and item.get("status") == "PENDING":
                    if item.get("row_ids") == row_ids and item.get("decision") == decision:
                        return item
                    raise BridgeError("Já existe uma decisão aguardando sincronização para esta fotografia", 409)
            event = {"event": "queued", "decision_id": uuid.uuid4().hex,
                     "asset_path": asset_path, "row_ids": row_ids,
                     "decision": decision, "notes": str(notes or "")[:1000],
                     "status": "PENDING", "created_at": datetime.now(timezone.utc).isoformat()}
            self._append(event)
            return event

    def pending(self, limit=100):
        items = [v for v in self._latest().values() if v.get("status") == "PENDING"]
        items.sort(key=lambda v: v.get("created_at", ""))
        return {"items": items[:limit], "count": len(items)}

    def status(self, decision_id):
        item = self._latest().get(str(decision_id))
        if not item:
            raise BridgeError("Decisão não encontrada", 404)
        return item

    def list_latest(self):
        return list(self._latest().values())

    def reset(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with self.lock:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.fchmod(fd, 0o600)
                os.fsync(fd)
            finally:
                os.close(fd)
        return {"ok": True, "cleared": True}

    def acknowledge(self, decisions):
        if not isinstance(decisions, list) or not 1 <= len(decisions) <= 100:
            raise BridgeError("Confirmações ausentes ou fora do limite", 400)
        latest = self._latest()
        confirmed = []
        with self.lock:
            for result in decisions:
                if not isinstance(result, dict) or result.get("verified") is not True:
                    raise BridgeError("Confirmação exige releitura positiva do manifesto", 409)
                decision_id = str(result.get("decision_id", ""))
                current = latest.get(decision_id)
                if not current or current.get("status") != "PENDING":
                    raise BridgeError("Decisão pendente não encontrada", 409)
                updated = result.get("updated")
                if type(updated) is not int or updated != len(current["row_ids"]):
                    raise BridgeError("Quantidade atualizada não confere com os IDs pendentes", 409)
                event = {**current, "event": "acknowledged", "status": "CONFIRMED",
                         "updated": updated, "confirmed_at": datetime.now(timezone.utc).isoformat()}
                self._append(event)
                latest[decision_id] = event
                confirmed.append(event)
        return {"ok": True, "confirmed": len(confirmed), "items": confirmed}


# Version 2 catalogue. Existing JSONL files remain the immutable compatibility
# source for pre-existing decisions; corrections are persisted independently.
PRODUCT_CATEGORIES = [
    ("KITS", "Kits"), ("DICHAVADORES", "Dichavadores"),
    ("CAPAS_ISQUEIROS", "Capas para isqueiros"), ("CASES_MOCOS", "Cases e Mocós"),
    ("PORTA_BECK_SLICK", "Porta beck e Slick"), ("OUTROS_PRODUTOS", "Outros produtos")
]
TRIAGE_LABELS = {"NAO_INTERESSA": "Não interessa",
                 "UM_DOIS_LAB_PRODUTOS": "um dois lab — Produtos",
                 "UM_DOIS_LAB_INSTITUCIONAL": "um dois lab — Institucional"}
VIDEO_TYPES = {".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
               ".mov": "video/quicktime", ".mkv": "video/x-matroska", ".avi": "video/x-msvideo",
               ".mpg": "video/mpeg", ".mpeg": "video/mpeg", ".3gp": "video/3gpp",
               ".wmv": "video/x-ms-wmv", ".mts": "video/mp2t", ".m2ts": "video/mp2t"}


def is_video_path(path):
    return os.path.splitext(path)[1].lower() in VIDEO_TYPES
BROWSER_IMAGES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                  ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
                  ".avif": "image/avif"}


class LibraryCatalog:
    """Read-only media origins; only the private catalogue is writable."""
    BUILTINS = (
        ("products", "um dois lab — Produtos", "products"),
        ("institutional", "um dois lab — Institucional", "institutional"),
        ("videos", "Acervo original — Vídeos", "videos"),
        ("legacy", "Acervo original — Galeria e limpeza", "legacy"),
    )

    def __init__(self, db_path, bridge, reviews, product_reviews, inventory, roots=None):
        self.db_path = db_path
        self.bridge, self.reviews, self.product_reviews, self.inventory = bridge, reviews, product_reviews, inventory
        self.roots = roots if roots is not None else {"media": "/media", "share": "/share"}
        self.lock = threading.RLock()
        self.snapshots = {}

    @contextlib.contextmanager
    def db(self):
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=15)
        try:
            os.chmod(self.db_path, 0o600)
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("CREATE TABLE IF NOT EXISTS libraries (id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, mount TEXT, folder TEXT, categories TEXT NOT NULL, UNIQUE(mount, folder))")
            conn.execute("CREATE TABLE IF NOT EXISTS category_events (seq INTEGER PRIMARY KEY AUTOINCREMENT, library TEXT NOT NULL REFERENCES libraries(id), path TEXT NOT NULL, category TEXT NOT NULL, updated_at TEXT NOT NULL)")
            conn.execute("CREATE INDEX IF NOT EXISTS category_latest ON category_events(library,path,seq)")
            for lid, name, kind in self.BUILTINS:
                cats = [{"id": i, "name": n, "active": True} for i, n in PRODUCT_CATEGORIES] if lid == "products" else []
                conn.execute("INSERT OR IGNORE INTO libraries VALUES (?,?,?,NULL,NULL,?)",
                             (lid, name, kind, json.dumps(cats, ensure_ascii=False)))
            conn.commit()
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def record(row):
        if row is None:
            raise BridgeError("Biblioteca não encontrada", 404)
        return {"id": row[0], "name": row[1], "kind": row[2], "mount": row[3],
                "folder": row[4], "categories": json.loads(row[5]),
                "read_only": True}

    def get(self, lid):
        if not isinstance(lid, str):
            raise BridgeError("Biblioteca inválida")
        with self.lock, self.db() as conn:
            return self.record(conn.execute("SELECT * FROM libraries WHERE id=?", (lid,)).fetchone())

    def libraries(self):
        with self.lock, self.db() as conn:
            return [self.record(r) for r in conn.execute("SELECT * FROM libraries ORDER BY CASE id WHEN 'products' THEN 0 WHEN 'institutional' THEN 1 WHEN 'videos' THEN 2 WHEN 'legacy' THEN 3 ELSE 4 END, name")]

    @staticmethod
    def name(value):
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80 or any(ord(c) < 32 for c in value):
            raise BridgeError("Nome obrigatório (até 80 caracteres)")
        return value.strip()

    @contextlib.contextmanager
    def directory(self, mount, relative=""):
        if not isinstance(mount, str) or mount not in self.roots:
            raise BridgeError("Origem não permitida")
        parts = safe_relative_path(relative).split("/") if relative else []
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = None
        try:
            fd = os.open(self.roots[mount], flags)
            for part in parts:
                nxt = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = nxt
        except OSError:
            if fd is not None:
                os.close(fd)
            raise BridgeError("Pasta indisponível ou não permitida", 404) from None
        try:
            yield fd
        finally:
            os.close(fd)

    def folders(self, mount, path=""):
        with self.directory(mount, path) as fd:
            try:
                with os.scandir(fd) as entries:
                    names = sorted(e.name for e in entries if not e.name.startswith(".") and
                                   e.is_dir(follow_symlinks=False))
            except OSError:
                raise BridgeError("Não foi possível listar a pasta", 503) from None
        return {"mount": mount, "path": path, "folders": names[:1000], "truncated": len(names) > 1000}

    def create(self, body):
        name = self.name(body.get("name"))
        mount = body.get("mount")
        folder = safe_relative_path(body.get("folder"))
        if mount == "media" and (folder == "MIDIAS2/UMDOISLAB-ACERVO" or
                any(folder.startswith("MIDIAS2/UMDOISLAB-ACERVO/" + root) or
                    ("MIDIAS2/UMDOISLAB-ACERVO/" + root).startswith(folder + "/")
                    for root in LocalInventoryStore.ROOTS)):
            raise BridgeError("Use as bibliotecas existentes para o acervo anual", 409)
        with self.directory(mount, folder):
            pass
        lid = uuid.uuid4().hex
        with self.lock, self.db() as conn:
            if conn.execute("SELECT 1 FROM libraries WHERE mount=? AND folder=?", (mount, folder)).fetchone():
                raise BridgeError("Pasta já cadastrada", 409)
            conn.execute("INSERT INTO libraries VALUES (?,?,?,?,?,?)",
                         (lid, name, "mounted", mount, folder, "[]"))
        return self.get(lid)

    def edit_category(self, body):
        lid = body.get("library")
        action = body.get("action")
        with self.lock, self.db() as conn:
            lib = self.record(conn.execute("SELECT * FROM libraries WHERE id=?", (lid,)).fetchone())
            if lib["kind"] == "legacy":
                raise BridgeError("Histórico original não editável")
            cats = lib["categories"]
            if action == "add":
                if len(cats) >= 100:
                    raise BridgeError("Limite de 100 categorias")
                entry = {"id": uuid.uuid4().hex, "name": self.name(body.get("name")), "active": True}
                cats.append(entry)
            else:
                entry = next((c for c in cats if c["id"] == body.get("id")), None)
                if entry is None:
                    raise BridgeError("Categoria não encontrada", 404)
                if action == "rename":
                    entry["name"] = self.name(body.get("name"))
                elif action == "archive":
                    entry["active"] = False
                elif action == "restore":
                    entry["active"] = True
                else:
                    raise BridgeError("Ação inválida")
            names = [c["name"].casefold() for c in cats if c["active"]]
            if len(names) != len(set(names)):
                raise BridgeError("Já existe uma categoria ativa com esse nome", 409)
            conn.execute("UPDATE libraries SET categories=? WHERE id=?", (json.dumps(cats, ensure_ascii=False), lid))
        return self.get(lid)

    def mounted_items(self, lib):
        result = []
        def walk(fd, prefix="", depth=0):
            if depth > 32:
                raise BridgeError("Profundidade máxima de pastas excedida", 409)
            with os.scandir(fd) as entries:
                for entry in entries:
                    if entry.name.startswith("."):
                        continue
                    path = prefix + entry.name
                    safe_relative_path(path)
                    if entry.is_dir(follow_symlinks=False):
                        child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                        try:
                            walk(child, path + "/", depth+1)
                        finally:
                            os.close(child)
                    elif entry.is_file(follow_symlinks=False):
                        ext = os.path.splitext(path)[1].lower()
                        if is_image_path(path) or ext in VIDEO_TYPES:
                            result.append({"path": path, "kind": "video" if ext in VIDEO_TYPES else "image",
                                           "size": entry.stat(follow_symlinks=False).st_size})
                            if len(result) > 50000:
                                raise BridgeError("Acervo excede 50.000 mídias; cadastre subpastas", 409)
        with self.directory(lib["mount"], lib["folder"]) as fd:
            try:
                walk(fd)
            except OSError:
                raise BridgeError("Origem indisponível durante a leitura; nenhum dado descartado", 503) from None
        return sorted(result, key=lambda e: e["path"])

    def legacy_items(self, lib):
        if self.bridge is None:
            raise BridgeError("Acervo original indisponível", 503)
        if lib["kind"] == "videos":
            return [{"path": p, "kind": "video"} for p in self.bridge.tinder_images(videos_only=True)["paths"]]
        inv = self.inventory.refresh(self.bridge)
        triage = self.reviews.list_latest()
        wanted = {"products": "UM_DOIS_LAB_PRODUTOS", "institutional": "UM_DOIS_LAB_INSTITUCIONAL"}.get(lib["kind"])
        result = [{"path": p, "kind": "image", "triage": triage.get(p, {}).get("relevance_class")}
                  for p in inv["paths"] if wanted is None or triage.get(p, {}).get("relevance_class") == wanted]
        if lib["kind"] == "legacy":
            result.extend({"path": p, "kind": "video"} for p in self.bridge.tinder_images(videos_only=True)["paths"])
        return result

    def latest(self, lid):
        result = {}
        if lid in ("products", "legacy"):
            result.update({p: v["relevance_class"] for p, v in self.product_reviews.list_latest().items()
                           if v.get("relevance_class") in ProductReviewStore.ALLOWED})
        with self.lock, self.db() as conn:
            source = "products" if lid == "legacy" else lid
            for path, cat in conn.execute("SELECT e.path,e.category FROM category_events e JOIN (SELECT path,MAX(seq) seq FROM category_events WHERE library=? GROUP BY path) m ON e.seq=m.seq", (source,)):
                result[path] = cat
        if lid == "legacy":
            result.update(self.latest("videos"))
        return result

    def items(self, lid, category=None):
        with self.lock:
            lib = self.get(lid)
            items = self.mounted_items(lib) if lib["kind"] == "mounted" else self.legacy_items(lib)
            latest = self.latest(lid)
            for item in items:
                item["category"] = latest.get(item["path"])
            self.snapshots[lid] = {item["path"] for item in items}
            if lid == "legacy":
                lib["categories"] = self.get("products")["categories"] + self.get("videos")["categories"]
            if category is not None:
                if not any(c["id"] == category for c in lib["categories"]):
                    raise BridgeError("Categoria não encontrada nesta biblioteca", 404)
                items = [item for item in items if item["category"] == category]
            return {"library": lib, "items": items,
                    "total": len(items), "classified": sum(item["category"] is not None for item in items)}

    @contextlib.contextmanager
    def open_mounted(self, lib, path):
        path = safe_relative_path(path)
        parts = path.split("/")
        rel = lib["folder"] + ("/" + "/".join(parts[:-1]) if len(parts) > 1 else "")
        ext = os.path.splitext(path)[1].lower()
        if not is_image_path(path) and ext not in VIDEO_TYPES:
            raise BridgeError("Tipo de mídia não permitido", 415)
        with self.directory(lib["mount"], rel) as fd:
            try:
                filefd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            except OSError:
                raise BridgeError("Mídia indisponível", 404) from None
            try:
                info = os.fstat(filefd)
                if not stat.S_ISREG(info.st_mode):
                    raise BridgeError("Apenas arquivos regulares", 415)
                with os.fdopen(filefd, "rb") as stream:
                    filefd = None
                    yield stream, info.st_size, BROWSER_IMAGES.get(ext) or VIDEO_TYPES.get(ext)
            finally:
                if filefd is not None:
                    os.close(filefd)

    def product_photo_metadata(self, lid, path):
        """Check current product membership; no prior full listing is required."""
        path = safe_relative_path(path)
        if lid != "products" or self.get(lid)["kind"] != "products":
            raise BridgeError("Download de foto restrito à biblioteca Produtos", 403)
        if self.bridge is None or self.bridge.expected_scope != "/MIDIAS2/UMDOISLAB-ACERVO":
            raise BridgeError("Origem do acervo não confirmada", 503)
        if self.reviews.list_latest().get(path, {}).get("relevance_class") != "UM_DOIS_LAB_PRODUTOS":
            raise BridgeError("Foto não pertence à biblioteca Produtos", 403)
        meta = SelectiveCleanup.image_metadata(self.bridge, path)
        mime = str(meta["type"]).lower()
        import re
        if not re.fullmatch(r"image/[a-z0-9][a-z0-9.+-]*", mime):
            raise BridgeError("Tipo da fotografia não confirmado", 415)
        # JPEG and other browser image formats must agree with their extension.
        expected = BROWSER_IMAGES.get(os.path.splitext(path)[1].lower())
        if expected and mime != expected:
            raise BridgeError("Tipo da fotografia divergente", 415)
        return mime

    def annual_video_metadata(self, path):
        path = safe_relative_path(path)
        if not is_video_path(path) or path.split("/", 1)[0] not in LocalInventoryStore.ROOTS:
            raise BridgeError("Vídeo fora do acervo anual", 403)
        if self.bridge is None or self.bridge.expected_scope != "/MIDIAS2/UMDOISLAB-ACERVO":
            raise BridgeError("Origem do acervo não confirmada", 503)
        meta = self.bridge.inspect(path)
        if not isinstance(meta, dict) or meta.get("type") == "directory" or not isinstance(meta.get("type"), str) or not meta["type"].startswith(("video/", "application/octet-stream")):
            raise BridgeError("Metadados do vídeo não confirmados", 409)
        return VIDEO_TYPES[os.path.splitext(path)[1].lower()]

    def save(self, body):
        lid = body.get("library")
        path = safe_relative_path(body.get("path"))
        cat = body.get("category")
        with self.lock:
            lib = self.get(lid)
            if lib["kind"] == "legacy" or not isinstance(cat, str) or not any(c["id"] == cat and c["active"] for c in lib["categories"]):
                raise BridgeError("Categoria não disponível", 409)
            if lib["kind"] == "mounted":
                with self.open_mounted(lib, path):
                    pass
            elif lib["kind"] == "videos":
                self.annual_video_metadata(path)
            else:
                if self.bridge is None:
                    raise BridgeError("Acervo original indisponível", 503)
                expected = "UM_DOIS_LAB_PRODUTOS" if lid == "products" else "UM_DOIS_LAB_INSTITUCIONAL"
                if self.reviews.list_latest().get(path, {}).get("relevance_class") != expected:
                    raise BridgeError("Foto não pertence à biblioteca", 409)
                SelectiveCleanup.image_metadata(self.bridge, path)
            if path not in self.snapshots.get(lid, set()):
                raise BridgeError("Atualize a biblioteca antes de classificar", 409)
            with self.db() as conn:
                conn.execute("INSERT INTO category_events(library,path,category,updated_at) VALUES (?,?,?,?)",
                             (lid, path, cat, datetime.now(timezone.utc).isoformat()))
            return {"library": lid, "path": path, "category": cat}


# PORTAL-TOOL-STD-001 v1.0: separate capability surface, not a second UI or database.
EMBEDDED_GET_ROUTES = frozenset(("/health", "/", "/v2/libraries", "/v2/folders", "/v2/items", "/v2/asset"))
EMBEDDED_POST_ROUTES = frozenset(("/v2/libraries", "/v2/categories", "/v2/decision"))


def embedded_route(route, method):
    if not isinstance(route, str) or not route.startswith("/embedded/"):
        return None
    target = route[len("/embedded"):]
    allowed = EMBEDDED_GET_ROUTES if method == "GET" else EMBEDDED_POST_ROUTES if method == "POST" else ()
    return target if target in allowed else None


def independent_cleanup_referrer(referer, origin, ingress_path):
    """Browser-only context guard. API key clients retain their existing contract."""
    import re
    from urllib.parse import urlsplit
    if not all(isinstance(v, str) and v for v in (referer, origin, ingress_path)):
        return False
    base = ingress_path.rstrip("/")
    if not re.fullmatch(r"/api/hassio_ingress/[A-Za-z0-9._~-]{1,512}", base):
        return False
    try:
        r, o = urlsplit(referer), urlsplit(origin)
        return (r.scheme in ("http", "https") and r.scheme == o.scheme and r.netloc == o.netloc
                and not r.username and not r.password and not r.query and not r.fragment
                and r.path in (base + "/", base + "/index.html"))
    except ValueError:
        return False


def build_handler(bridge: MediaBridge, api_key: str, reviews: ReviewStore | None = None, manifest: N8nManifestClient | None = None, manifest_store: ManifestSnapshotStore | None = None, decision_queue: DecisionQueue | None = None, inventory_store: LocalInventoryStore | None = None, library_roots=None):
    reviews = reviews or ReviewStore("/tmp/media-bridge-reviews-test.jsonl")
    manifest_store = manifest_store or ManifestSnapshotStore("/tmp/media-bridge-manifest-test.json")
    decision_queue = decision_queue or DecisionQueue("/tmp/media-bridge-decisions-test.jsonl")
    inventory_store = inventory_store or LocalInventoryStore("/tmp/media-bridge-inventory-test.json")
    reviews.lock = threading.RLock()
    product_reviews = ProductReviewStore(os.path.join(os.path.dirname(reviews.path), "product_reviews.jsonl"))
    cleanup = SelectiveCleanup(bridge, reviews, inventory_store)
    catalog = LibraryCatalog(os.path.join(os.path.dirname(reviews.path), "libraries.sqlite3"), bridge, reviews, product_reviews, inventory_store, roots=library_roots)
    class Handler(BaseHTTPRequestHandler):
        server_version = "UmdoislabMediaBridge/0.1"

        def _authorized(self):
            supplied = self.headers.get("X-Bridge-Key", "")
            return bool(supplied) and hmac.compare_digest(supplied, api_key)

        def _route(self):
            from urllib.parse import urlsplit
            raw_path = urlsplit(self.path).path
            peer = (self.client_address[0] or "").lower().split("%", 1)[0]
            if peer.startswith("::ffff:"):
                peer = peer[7:]
            # The Supervisor Ingress proxy is 172.30.32.2. The HA-MCP
            # internal proxy is 172.30.32.1 and forwards only requests marked
            # by Supervisor as core.ingress; it is trusted for the same
            # read/review-only browser surface, never for file mutations.
            trusted_ingress = peer == "172.30.32.2" or (
                peer == "172.30.32.1" and self.headers.get("X-Hass-Source") == "core.ingress"
            )
            if trusted_ingress:
                header = self.headers.get("X-Ingress-Path", "").strip().rstrip("/")
                prefix = "/api/hassio_ingress/"
                if not header.startswith(prefix):
                    return None, False
                token = header[len(prefix):]
                if not token or "/" in token or "\\\\" in token or not all(c.isalnum() or c in "-_." for c in token):
                    return None, False
                base = prefix + token
                if raw_path == base or raw_path == base + "/":
                    route = "/"
                elif raw_path.startswith(base + "/"):
                    route = raw_path[len(base):]
                elif raw_path.startswith(prefix):
                    return None, False
                else:
                    route = raw_path if raw_path.startswith("/") and not raw_path.startswith("//") else None
                return route, route is not None
            return raw_path, self._authorized()

        def _same_origin(self):
            origin, host = self.headers.get("Origin"), self.headers.get("Host")
            if not origin or not host:
                return False
            try:
                return urlsplit(origin).netloc.lower() == host.lower()
            except ValueError:
                return False

        def _send(self, status, payload):
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            route, allowed = self._route()
            if route == "/health":
                self._send(200, {"ok": True, "service": "media-bridge", "configured": bridge is not None})
                return
            if route in ("/v1/items", "/v1/search", "/v1/metadata", "/v1/preview", "/v1/reviews", "/v1/media", "/v1/tinder") and bridge is None:
                self._send(503, {"error": "not_configured"})
                return
            if not allowed or route is None:
                self._send(403, {"error": "forbidden"})
                return
            embedded = route.startswith("/embedded/") or route == "/embedded"
            if embedded:
                route = embedded_route(route, "GET")
                if route is None:
                    self._send(403, {"error": "embedded_route_not_allowed"})
                    return
                if route == "/health":
                    self._send(200, {"service": "central-de-midias", "contract": "1.0", "mode": "embedded", "ready": bridge is not None})
                    return
            if route == "/" or route == "/index.html":
                try:
                    with open(os.path.join(os.path.dirname(__file__), "web", "index.html"), "rb") as handle:
                        raw = handle.read(512 * 1024)
                    if embedded:
                        raw = raw.replace(b"<body>", b'<body data-portal-embedded="1">', 1)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Referrer-Policy", "same-origin")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    if embedded:
                        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; object-src 'none'; frame-src 'none'; form-action 'none'")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    self._send(503, {"error": "gallery_not_built"})
                return
            if route.startswith("/v2/"):
                from urllib.parse import parse_qs, urlsplit
                params = parse_qs(urlsplit(self.path).query)
                value = lambda k, default="": params.get(k, [default])[0]
                try:
                    if route == "/v2/libraries":
                        self._send(200, {"libraries": catalog.libraries(), "mounts": list(catalog.roots)})
                    elif route == "/v2/folders":
                        self._send(200, catalog.folders(value("mount"), value("path")))
                    elif route == "/v2/items":
                        self._send(200, catalog.items(value("library"), value("category") or None))
                    elif route == "/v2/asset":
                        self._asset(catalog, value("library"), value("path"), value("size", "small"), value("download") == "1")
                    else:
                        self._send(404, {"error": "not_found"})
                except BridgeError as exc:
                    self._send(exc.status, {"error": str(exc)})
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            if bridge is None:
                self._send(503, {"error": "not_configured"})
                return
            from urllib.parse import parse_qs, urlsplit
            parsed = urlsplit(self.path)
            params = parse_qs(parsed.query)
            try:
                if route == "/v1/items":
                    self._send(200, bridge.list(params.get("path", [""])[0]))
                elif route == "/v1/search":
                    try:
                        limit = int(params.get("limit", ["1000"])[0])
                        newer = params.get("newerThan", [None])[0]
                        older = params.get("olderThan", [None])[0]
                        newer = int(newer) if newer is not None else None
                        older = int(older) if older is not None else None
                    except (TypeError, ValueError):
                        raise BridgeError("Parâmetros numéricos de busca inválidos")
                    self._send(200, bridge.search(params.get("path", [""])[0],
                        params.get("query", ["type:image"])[0], limit=limit,
                        newer_than=newer, older_than=older))
                elif route == "/v1/metadata":
                    self._send(200, bridge.inspect(params.get("path", [""])[0]))
                elif route == "/v1/preview":
                    import base64
                    path = safe_relative_path(params.get("path", [""])[0])
                    mime, raw = bridge.client.preview(path, params.get("size", ["small"])[0])
                    self._send(200, {"mime": mime, "bytes": len(raw),
                                     "base64": base64.b64encode(raw).decode("ascii")})
                elif route == "/v1/media":
                    inventory = inventory_store.refresh(bridge)
                    local_reviews = reviews.list_latest()
                    counts = {"NAO_INTERESSA": 0, "UM_DOIS_LAB_PRODUTOS": 0,
                              "UM_DOIS_LAB_INSTITUCIONAL": 0}
                    local_reviews = {path: local_reviews[path] for path in inventory["paths"] if path in local_reviews}
                    for decision in local_reviews.values():
                        category = decision.get("relevance_class")
                        if category in counts:
                            counts[category] += 1
                    total = len(inventory["paths"])
                    classified = sum(1 for path in inventory["paths"] if path in local_reviews)
                    self._send(200, {"paths": inventory["paths"], "reviews": local_reviews,
                                     "total": total, "classified": classified,
                                     "pending": total - classified, "categories": counts,
                                     "counts_by_year": inventory["counts"], "product_reviews": {p: {"path": p, "relevance_class": cat} for p, cat in catalog.latest("products").items() if local_reviews.get(p, {}).get("relevance_class") == "UM_DOIS_LAB_PRODUTOS"}})
                elif route == "/v1/reviews":
                    self._send(200, reviews.list_latest())
                elif route == "/v1/tinder":
                    if bridge is None:
                        raise BridgeError("FileBrowser indisponível", 503)
                    inventory = inventory_store.refresh(bridge)
                    all_images = inventory["paths"]
                    local_reviews = reviews.list_latest()
                    pending = [path for path in all_images if path not in local_reviews]
                    self._send(200, {"paths": pending, "total": len(all_images),
                                     "completed": len(all_images) - len(pending),
                                     "counts": inventory["counts"]})
                elif route == "/v1/suggestions":
                    snapshot = manifest_store.load()
                    snapshot["decisions"] = decision_queue.list_latest()
                    self._send(200, snapshot)
                elif route == "/v1/decision-status":
                    decision_id = params.get("decision_id", [""])[0]
                    self._send(200, decision_queue.status(decision_id))
                elif route == "/v1/sync-status":
                    snapshot = manifest_store.load()
                    self._send(200, {"status": snapshot.get("sync_status", "UNKNOWN"),
                                     "synced_at": snapshot.get("synced_at"),
                                     "totalRows": snapshot.get("totalRows", 0),
                                     "totalAssets": snapshot.get("totalAssets", 0)})
                elif route == "/v1/decisions/pending":
                    if not self._authorized():
                        self._send(403, {"error": "forbidden"})
                        return
                    self._send(200, decision_queue.pending())
                else:
                    self._send(404, {"error": "not_found"})
            except BridgeError as exc:
                self._send(exc.status, {"error": str(exc)})

        def _asset(self, catalog, lid, path, size, download=False):
            lib = catalog.get(lid)
            path = safe_relative_path(path)
            if download and not is_video_path(path):
                mime = catalog.product_photo_metadata(lid, path)
                with catalog.bridge.client.original_photo_stream(path, mime) as (stream, length):
                    self._send_asset(stream, length, mime, path, True, 0, length-1, 200,
                                     original_photo=True)
                return
            if path not in catalog.snapshots.get(lid, set()):
                raise BridgeError("Mídia não pertence ao inventário atual", 404)
            annual_video = lib["kind"] in ("videos", "legacy") and is_video_path(path)
            if lib["kind"] != "mounted" and not annual_video:
                if catalog.bridge is None:
                    raise BridgeError("Acervo original indisponível", 503)
                mime, raw = catalog.bridge.client.preview(path, size)
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "private, no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(raw)
                return
            if annual_video:
                mime = catalog.annual_video_metadata(path)
                length = catalog.bridge.client.video_length(path)
                interval = self._range(length)
                if interval is None:
                    return
                start, end, status = interval
                with catalog.bridge.client.video_stream(path, start, end, length) as stream:
                    self._send_asset(stream, length, mime, path, download, start, end, status)
                return
            with catalog.open_mounted(lib, path) as (stream, length, mime):
                if mime is None:
                    raise BridgeError("Formato sem prévia no navegador", 415)
                interval = self._range(length)
                if interval is None:
                    return
                start, end, status = interval
                stream.seek(start)
                self._send_asset(stream, length, mime, path, download, start, end, status)

        def _range(self, length):
            start, end = 0, length - 1
            range_value = self.headers.get("Range")
            if not range_value:
                return start, end, 200
            import re
            match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", range_value)
            if match and any(match.groups()) and length:
                first, last = match.groups()
                if first:
                    start, end = int(first), min(int(last), length-1) if last else length-1
                else:
                    start = max(0, length-int(last))
                if start < length and end >= start:
                    return start, end, 206
            self.send_response(416)
            self.send_header("Content-Range", "bytes */%d" % length)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None

        def _send_asset(self, stream, length, mime, path, download, start, end, status, original_photo=False):
            amount = max(0, end-start+1)
            self.send_response(status)
            self.send_header("Content-Type", "application/octet-stream" if download and not original_photo else mime)
            if download:
                from urllib.parse import quote
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(path.split("/")[-1], safe=""))
            self.send_header("Content-Length", str(amount))
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Accept-Ranges", "none" if original_photo else "bytes")
            if status == 206:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, length))
            self.end_headers()
            while amount:
                chunk = stream.read(min(amount, 262144))
                if not chunk:
                    self.close_connection = True
                    break
                self.wfile.write(chunk)
                amount -= len(chunk)

        def do_POST(self):
            route, allowed = self._route()
            if not allowed or route is None:
                self._send(403, {"error": "forbidden"})
                return
            if route.startswith("/embedded/") or route == "/embedded":
                route = embedded_route(route, "POST")
                if route is None:
                    self._send(403, {"error": "embedded_route_not_allowed"})
                    return
            # A browser request from the embedded UI cannot escape its surface
            # through an absolute URL to a destructive standalone endpoint.
            if (route.startswith("/v1/cleanup/") or route == "/v1/tinder/reset") and not self._authorized():
                if not independent_cleanup_referrer(self.headers.get("Referer"), self.headers.get("Origin"),
                                                    self.headers.get("X-Ingress-Path")):
                    self._send(403, {"error": "independent_context_required"})
                    return
            if route.startswith("/v2/"):
                if not self._authorized() and (not self._same_origin() or
                        self.client_address[0] not in ("172.30.32.2", "::ffff:172.30.32.2")):
                    self._send(403, {"error": "same_origin_required"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 16384:
                        raise BridgeError("Corpo inválido")
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(body, dict):
                        raise BridgeError("JSON deve ser objeto")
                    if route == "/v2/libraries":
                        result = catalog.create(body)
                    elif route == "/v2/categories":
                        result = catalog.edit_category(body)
                    elif route == "/v2/decision":
                        with reviews.lock:
                            result = catalog.save(body)
                    else:
                        self._send(404, {"error": "not_found"})
                        return
                    self._send(200, result)
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
                    self._send(400, {"error": "JSON inválido"})
                except BridgeError as exc:
                    self._send(exc.status, {"error": str(exc)})
                return
            if route in ("/v1/products", "/v1/cleanup/pending-plan", "/v1/cleanup/mark-pending", "/v1/cleanup/prepare", "/v1/cleanup/step"):
                # A destructive browser operation is allowed only via actual Supervisor Ingress,
                # not the HA-MCP diagnostic proxy. Internal key auth remains supported.
                if not self._authorized() and (not self._same_origin() or
                        (route.startswith("/v1/cleanup/") and self.client_address[0] not in ("172.30.32.2", "::ffff:172.30.32.2"))):
                    self._send(403, {"error": "same_origin_required"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 16384:
                        raise BridgeError("Corpo inválido")
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(body, dict):
                        raise BridgeError("JSON deve ser objeto")
                    if bridge is None:
                        raise BridgeError("Ponte não configurada", 503)
                    with reviews.lock:
                        if route == "/v1/products":
                            path = safe_relative_path(body.get("path"))
                            if reviews.list_latest().get(path, {}).get("relevance_class") != "UM_DOIS_LAB_PRODUTOS":
                                raise BridgeError("Apenas fotos de produtos", 409)
                            SelectiveCleanup.image_metadata(bridge, path)
                            category = body.get("decision")
                            if not isinstance(category, str) or category not in ProductReviewStore.ALLOWED:
                                raise BridgeError("Categoria inválida")
                            result = product_reviews.save(path, category)
                        elif route == "/v1/cleanup/pending-plan":
                            result = cleanup.pending_plan()
                        elif route == "/v1/cleanup/mark-pending":
                            result = cleanup.mark_pending(body)
                        elif route == "/v1/cleanup/prepare":
                            result = cleanup.prepare()
                        else:
                            result = cleanup.step(body)
                    self._send(200, result)
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    self._send(400, {"error": "JSON inválido"})
                except BridgeError as exc:
                    self._send(exc.status, {"error": str(exc)})
                return
            if route == "/v1/tinder/reset":
                if not self._authorized() and not self._same_origin():
                    self._send(403, {"error": "same_origin_required"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length > 1024:
                        raise BridgeError("Corpo excede 1 KiB")
                    if length:
                        body = json.loads(self.rfile.read(length).decode("utf-8"))
                        if not isinstance(body, dict) or body.get("confirm") != "ZERAR_CLASSIFICACOES":
                            raise BridgeError("Confirmação de reinício inválida")
                    reviews.reset()
                    decision_queue.reset()
                    manifest_store.save({"items": [], "totalRows": 0, "totalAssets": 0})
                    self._send(200, {"ok": True, "reviews_cleared": True,
                                     "decisions_cleared": True, "legacy_manifest_cleared": True})
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send(400, {"error": "JSON inválido"})
                except BridgeError as exc:
                    self._send(exc.status, {"error": str(exc)})
                return
            if route == "/v1/manifest/sync":
                if not self._authorized():
                    self._send(403, {"error": "forbidden"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0 or length > 8 * 1024 * 1024:
                        raise BridgeError("Manifesto ausente ou excede 8 MiB", 413)
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    self._send(200, manifest_store.save(body))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send(400, {"error": "JSON inválido"})
                except BridgeError as exc:
                    self._send(exc.status, {"error": str(exc)})
                return
            if route == "/v1/decisions/ack":
                if not self._authorized():
                    self._send(403, {"error": "forbidden"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0 or length > 65536:
                        raise BridgeError("Confirmação ausente ou excede 64 KiB")
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(body, dict):
                        raise BridgeError("JSON deve ser um objeto")
                    self._send(200, decision_queue.acknowledge(body.get("decisions")))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send(400, {"error": "JSON inválido"})
                except BridgeError as exc:
                    self._send(exc.status, {"error": str(exc)})
                return
            if route == "/v1/decision":
                if not self._authorized() and not self._same_origin():
                    self._send(403, {"error": "same_origin_required"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0 or length > 16384:
                        raise BridgeError("Corpo ausente ou excede 16 KiB")
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(body, dict):
                        raise BridgeError("JSON deve ser um objeto")
                    path = safe_relative_path(str(body.get("asset_path", "")).lstrip("/"))
                    if bridge is None:
                        raise BridgeError("Ponte não configurada", 503)
                    metadata = bridge.inspect(path)
                    if not isinstance(metadata, dict) or not str(metadata.get("type", "")).lower().startswith("image/"):
                        raise BridgeError("A revisão aceita somente imagens", 415)
                    decision = body.get("decision")
                    if decision not in ("1-2_LAB", "NAO_INTERESSA", "REVISAR"):
                        raise BridgeError("Decisão humana inválida")
                    row_ids = body.get("row_ids")
                    if not isinstance(row_ids, list) or not 1 <= len(row_ids) <= 50:
                        raise BridgeError("IDs de revisão ausentes ou fora do limite")
                    if any(type(value) is not int or value <= 0 for value in row_ids):
                        raise BridgeError("IDs de revisão inválidos")
                    result = decision_queue.enqueue("/" + path, row_ids, decision,
                                                     str(body.get("notes", ""))[:1000])
                    self._send(200, {"ok": True, "queued": True,
                                     "decision_id": result["decision_id"],
                                     "status": result["status"],
                                     "message": "Decisão registrada na fila persistente; aguardando confirmação do manifesto n8n."})
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    self._send(400, {"error": "JSON inválido"})
                except BridgeError as exc:
                    self._send(exc.status, {"error": str(exc)})
                return
            if route == "/v1/tinder":
                if not self._authorized() and not self._same_origin():
                    self._send(403, {"error": "same_origin_required"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 16384:
                        raise BridgeError("Corpo inválido")
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    allowed_decisions = ("NAO_INTERESSA", "UM_DOIS_LAB_PRODUTOS", "UM_DOIS_LAB_INSTITUCIONAL")
                    if not isinstance(body, dict) or body.get("decision") not in allowed_decisions:
                        raise BridgeError("Decisão inválida")
                    path = safe_relative_path(body.get("path"))
                    if path.split("/", 1)[0] not in ("Fotos de 2023", "Fotos de 2024", "Fotos de 2025", "Fotos de 2026") or not is_image_path(path):
                        raise BridgeError("Fotografia fora do escopo anual")
                    if bridge is None:
                        raise BridgeError("Ponte não configurada", 503)
                    metadata = bridge.inspect(path)
                    if not isinstance(metadata, dict) or not str(metadata.get("type", "")).lower().startswith("image/"):
                        raise BridgeError("Somente imagens", 415)
                    self._send(200, reviews.save(path, body["decision"]))
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    self._send(400, {"error": "JSON inválido"})
                except BridgeError as exc:
                    self._send(exc.status, {"error": str(exc)})
                return
            # Legacy local review route retained for backward compatibility only.
            if route == "/v1/reviews":
                if not self._authorized() and not self._same_origin():
                    self._send(403, {"error": "same_origin_required"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0 or length > 16384:
                        raise BridgeError("Corpo ausente ou excede 16 KiB")
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(body, dict):
                        raise BridgeError("JSON deve ser um objeto")
                    path = safe_relative_path(body.get("path"))
                    if bridge is None:
                        raise BridgeError("Ponte não configurada", 503)
                    metadata = bridge.inspect(path)
                    if not isinstance(metadata, dict) or not str(metadata.get("type", "")).lower().startswith("image/"):
                        raise BridgeError("A revisão aceita somente imagens", 415)
                    event = reviews.save(path, body.get("relevance_class"), body.get("top_group"))
                    self._send(200, event)
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    self._send(400, {"error": "JSON inválido"})
                except BridgeError as exc:
                    self._send(exc.status, {"error": str(exc)})
                return
            # Destructive/mutating FileBrowser operations are not exposed through the gallery.
            if not self._authorized():
                self._send(403, {"error": "bridge_key_required"})
                return
            if bridge is None:
                self._send(503, {"error": "not_configured"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 65536:
                    raise BridgeError("Corpo ausente ou excede 64 KiB")
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(body, dict):
                    raise BridgeError("JSON deve ser um objeto")
                if route == "/v1/folders":
                    result = bridge.create_folder(body.get("path"), apply=body.get("apply", False), confirmation=body.get("confirmation"))
                elif route == "/v1/move":
                    result = bridge.move(body.get("source"), body.get("destination"), apply=body.get("apply", False), confirmation=body.get("confirmation"))
                elif route == "/v1/quarantine":
                    result = bridge.quarantine(body.get("path"), apply=body.get("apply", False), confirmation=body.get("confirmation"))
                elif route == "/v1/purge-quarantine":
                    result = bridge.purge_quarantined_file(body.get("path"), apply=body.get("apply", False), confirmation=body.get("confirmation"))
                else:
                    self._send(404, {"error": "not_found"})
                    return
                self._send(200, result)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                self._send(400, {"error": "JSON inválido"})
            except BridgeError as exc:
                self._send(exc.status, {"error": str(exc)})

        def log_message(self, fmt, *args):
            # Do not log headers, URLs with tokens, or request bodies.
            return

    return Handler


def main():
    required = {
        "FILEBROWSER_URL": os.environ.get("FILEBROWSER_URL", ""),
        "FILEBROWSER_API_TOKEN": os.environ.get("FILEBROWSER_API_TOKEN", ""),
        "FILEBROWSER_EXPECTED_USERNAME": os.environ.get("FILEBROWSER_EXPECTED_USERNAME", ""),
        "FILEBROWSER_EXPECTED_SCOPE": os.environ.get("FILEBROWSER_EXPECTED_SCOPE", ""),
        "BRIDGE_API_KEY": os.environ.get("BRIDGE_API_KEY", ""),
    }
    missing = [name for name, value in required.items() if not value]
    bridge = None
    api_key = ""
    if missing:
        print(json.dumps({"event": "not_configured", "missing": missing}), flush=True)
    else:
        url = required["FILEBROWSER_URL"]
        token = required["FILEBROWSER_API_TOKEN"]
        username = required["FILEBROWSER_EXPECTED_USERNAME"]
        scope = required["FILEBROWSER_EXPECTED_SCOPE"]
        api_key = required["BRIDGE_API_KEY"]
        if len(api_key) < 32:
            raise SystemExit("BRIDGE_API_KEY deve ter ao menos 32 caracteres")
        client = FileBrowserClient(url, token, os.environ.get("FILEBROWSER_SOURCE", "default"))
        client.discover_base_path()
        print(json.dumps({"event": "ingress_prefix_discovered"}), flush=True)
        identity = client.verify_identity(username, scope)
        print(json.dumps({"event": "identity_verified", **identity}), flush=True)
        audit = AuditLog(os.environ.get("AUDIT_LOG", "/data/audit.jsonl"))
        bridge = MediaBridge(client, audit, scope, username)
    port = int(os.environ.get("PORT", "8090"))
    reviews = ReviewStore(os.environ.get("REVIEWS_LOG", "/data/reviews.jsonl"))
    manifest_store = ManifestSnapshotStore(os.environ.get("MANIFEST_CACHE", "/data/manifest.json"))
    decision_queue = DecisionQueue(os.environ.get("DECISION_QUEUE", "/data/decisions.jsonl"))
    inventory_store = LocalInventoryStore(os.environ.get("MEDIA_INVENTORY", "/data/media_inventory.json"))
    server = ThreadingHTTPServer(( "0.0.0.0", port),
        build_handler(bridge, api_key, reviews, None, manifest_store, decision_queue, inventory_store))
    server.serve_forever()


if __name__ == "__main__":
    main()
