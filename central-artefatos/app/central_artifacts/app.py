"""Standalone Home Assistant Ingress application for Central de Artefatos.

The browser talks only to this app. The source token stays server-side and the
Tailscale Serve capability header is injected by Serve on the outbound request.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import http.client
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import socket
import ssl
import stat
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener

logger = logging.getLogger("central_artifacts")

INGRESS_PROXY = ipaddress.ip_address("172.30.32.2")
INGRESS_PORT = 8099
OPTIONS_PATH = Path("/data/options.json")
WEB_ROOT = Path(__file__).with_name("web")
MAX_OPTIONS_BYTES = 32 * 1024
MAX_JSON_BYTES = 1024 * 1024
MAX_ARTIFACT_BYTES = 3 * 1024 * 1024
STREAM_BUFFER = 64 * 1024
SOURCE_TIMEOUT_SECONDS = 30

_JOB_ID = re.compile(r"^[0-9a-f]{32}$")
_ARTIFACT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_ALLOWED_FILTERS = {
    "job_id", "project_alias", "repository_full_name", "branch", "commit",
    "job_state", "recipe", "name", "from", "to", "limit", "cursor",
}


class AppConfigError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class UpstreamError(RuntimeError):
    def __init__(self, status: int):
        self.status = status
        super().__init__("source_unavailable")


@dataclass(frozen=True)
class AppConfig:
    source_url: str
    source_token: str = field(repr=False)
    admin_user_ids: frozenset[str] = frozenset()
    source_ip: str = ""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Connect by explicitly provisioned private Tailnet IP, retaining the logical
# hostname for HTTP Host, SNI and certificate verification. Never use public
# DNS for the source and never inherit HTTP(S)_PROXY environment settings.
_TAILNET_IPV4 = ipaddress.ip_network("100.64.0.0/10")


def _private_ip(value) -> str:
    if not isinstance(value, str):
        raise AppConfigError("source_ip_invalid")
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError as exc:
        raise AppConfigError("source_ip_invalid") from exc
    if not isinstance(address, ipaddress.IPv4Address) or address not in _TAILNET_IPV4:
        raise AppConfigError("source_ip_invalid")
    return str(address)


class _PrivateHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, *, private_ip, **kwargs):
        super().__init__(host, **kwargs)
        self._private_ip = _private_ip(private_ip)
        self._create_connection = self._connect_private

    def _connect_private(self, address, timeout, source_address):
        return socket.create_connection((self._private_ip, address[1]), timeout, source_address)


class _PrivateHTTPSHandler(HTTPSHandler):
    def __init__(self, private_ip):
        super().__init__(context=ssl.create_default_context())
        self._private_ip = _private_ip(private_ip)

    def https_open(self, request):
        def connection(host, **kwargs):
            return _PrivateHTTPSConnection(host, private_ip=self._private_ip, **kwargs)
        return self.do_open(connection, request, context=self._context)

_DOWNLOAD_SLOT = threading.BoundedSemaphore(1)


def _read_options(path: Path | None = None) -> dict:
    options_path = path or Path(os.environ.get("CENTRAL_ARTIFACTS_OPTIONS_PATH", str(OPTIONS_PATH)))
    options_path = options_path if options_path.is_absolute() else options_path.absolute()
    if not options_path.name or options_path.name in {".", ".."}:
        raise AppConfigError("options_file_invalid")

    directory_flags = os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0)
    directory_fd = os.open("/", directory_flags)
    file_fd = None
    try:
        for component in options_path.parts[1:-1]:
            try:
                child_fd = os.open(component, directory_flags, dir_fd=directory_fd)
            except FileNotFoundError as exc:
                raise AppConfigError("options_unavailable") from exc
            os.close(directory_fd)
            directory_fd = child_fd
        parent_info = os.fstat(directory_fd)
        if (
            not stat.S_ISDIR(parent_info.st_mode)
            or parent_info.st_uid not in {0, os.getuid()}
            or parent_info.st_mode & 0o022
        ):
            raise AppConfigError("options_file_invalid")

        file_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            file_fd = os.open(options_path.name, file_flags, dir_fd=directory_fd)
        except OSError as exc:
            raise AppConfigError("options_unavailable") from exc
        info = os.fstat(file_fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_size > MAX_OPTIONS_BYTES
            or info.st_uid not in {0, os.getuid()}
            or stat.S_IMODE(info.st_mode) & 0o022
            or info.st_nlink != 1
            or info.st_dev != parent_info.st_dev
        ):
            raise AppConfigError("options_file_invalid")
        chunks = bytearray()
        while len(chunks) <= MAX_OPTIONS_BYTES:
            block = os.read(file_fd, min(STREAM_BUFFER, MAX_OPTIONS_BYTES + 1 - len(chunks)))
            if not block:
                break
            chunks.extend(block)
        after = os.fstat(file_fd)
        if (
            len(chunks) != info.st_size
            or len(chunks) > MAX_OPTIONS_BYTES
            or (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            != (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
        ):
            raise AppConfigError("options_file_changed")
        values = json.loads(bytes(chunks))
    except AppConfigError:
        raise
    except (OSError, ValueError, UnicodeError, RecursionError) as exc:
        raise AppConfigError("options_unavailable") from exc
    finally:
        if file_fd is not None:
            os.close(file_fd)
        os.close(directory_fd)

    if not isinstance(values, dict):
        raise AppConfigError("options_invalid")
    return values


def load_admin_user_ids(path: Path | None = None) -> frozenset[str]:
    values = _read_options(path)
    admin_value = values.get("admin_user_ids", "")
    if not isinstance(admin_value, str):
        raise AppConfigError("admin_user_ids_invalid")
    admin_ids = frozenset(value.strip() for value in admin_value.split(",") if value.strip())
    if any(len(value) > 128 or any(ord(char) < 33 for char in value) for value in admin_ids):
        raise AppConfigError("admin_user_ids_invalid")
    return admin_ids


def load_config(path: Path | None = None) -> AppConfig:
    values = _read_options(path)
    source_url = values.get("source_url")
    source_token = values.get("source_token")
    if not isinstance(source_url, str) or not isinstance(source_token, str):
        raise AppConfigError("options_invalid")

    parsed = urlsplit(source_url.strip())
    try:
        source_port = parsed.port
    except ValueError as exc:
        raise AppConfigError("source_url_invalid") from exc
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or not parsed.hostname
        or not parsed.hostname.lower().endswith(".ts.net")
        or source_port not in {None, 443, 10001}
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise AppConfigError("source_url_invalid")
    token = source_token.strip()
    if len(token) < 32 or any(character.isspace() for character in token):
        raise AppConfigError("source_token_invalid")

    return AppConfig(
        source_url=source_url.strip().rstrip("/"),
        source_token=token,
        admin_user_ids=load_admin_user_ids(path),
        source_ip=_private_ip(values.get("source_ip")),
    )


def ingress_user(client_address: str, headers) -> str | None:
    try:
        address = ipaddress.ip_address(client_address.split("%", 1)[0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
    except ValueError:
        return None
    if address != INGRESS_PROXY:
        return None
    user_id = headers.get("X-Remote-User-Id", "").strip()
    if not user_id or len(user_id) > 128 or any(ord(char) < 33 for char in user_id):
        return None
    return user_id


def _safe_filename(value: str) -> str:
    result = re.sub(r"[^A-Za-z0-9._-]", "_", value)
    return result[:120] or "artifact"


def _parse_range(value: str | None, size: int) -> tuple[int, int, int] | None:
    if size <= 0:
        return None
    if value is None:
        return (0, size - 1, 200)
    if not value.startswith("bytes=") or "," in value:
        return None
    spec = value[6:].strip()
    if spec.count("-") != 1:
        return None
    first, last = spec.split("-", 1)
    if (first and not re.fullmatch(r"[0-9]+", first)) or (last and not re.fullmatch(r"[0-9]+", last)):
        return None
    try:
        if not first:
            suffix = int(last)
            if suffix <= 0:
                return None
            start, end = max(0, size - suffix), size - 1
        else:
            start = int(first)
            end = int(last) if last else size - 1
            if start < 0 or start >= size or end < start:
                return None
            end = min(end, size - 1)
    except (TypeError, ValueError):
        return None
    return start, end, 206


def _upstream_url(config: AppConfig, path: str, query: str = "") -> str:
    return config.source_url + path + (("?" + query) if query else "")


def _open_upstream(config: AppConfig, path: str, *, query: str = "", method: str = "GET", range_header: str | None = None):
    headers = {
        "Authorization": f"Bearer {config.source_token}",
        "Accept": "application/json, application/octet-stream",
        "User-Agent": "Central-de-Artefatos/0.1",
    }
    if range_header:
        headers["Range"] = range_header
    request = Request(
        _upstream_url(config, path, query),
        headers=headers,
        method=method,
    )
    try:
        opener = build_opener(ProxyHandler({}), _NoRedirect(), _PrivateHTTPSHandler(config.source_ip))
        return opener.open(request, timeout=SOURCE_TIMEOUT_SECONDS)
    except HTTPError as exc:
        status = exc.code
        exc.close()
        raise UpstreamError(status) from None
    except (URLError, TimeoutError, OSError, AppConfigError):
        raise UpstreamError(503) from None


def _map_upstream_status(status: int) -> tuple[int, str]:
    if status == 400:
        return 400, "invalid_request"
    if status == 404:
        return 404, "artifact_not_found"
    if status == 409:
        return 409, "artifact_integrity_failed"
    if status == 410:
        return 410, "artifact_expired"
    if status == 416:
        return 416, "range_not_satisfiable"
    if status == 429:
        return 429, "rate_limited"
    return 503, "source_unavailable"


def _read_upstream_json(config: AppConfig, path: str, *, query: str = "") -> dict:
    try:
        response = _open_upstream(config, path, query=query)
        with response:
            raw = response.read(MAX_JSON_BYTES + 1)
    except UpstreamError:
        raise
    except (OSError, ValueError):
        raise UpstreamError(503) from None
    if len(raw) > MAX_JSON_BYTES:
        raise UpstreamError(502)
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise UpstreamError(502) from None
    if not isinstance(value, dict):
        raise UpstreamError(502)
    return value


def _valid_timestamp(value) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= 40 and value.endswith("Z")


def sanitize_metadata(value: dict, *, expected_job: str | None = None, expected_artifact: str | None = None) -> dict:
    if not isinstance(value, dict):
        raise UpstreamError(502)
    job_id = value.get("job_id")
    artifact_id = value.get("artifact_id")
    if (
        not isinstance(job_id, str)
        or not _JOB_ID.fullmatch(job_id)
        or not isinstance(artifact_id, str)
        or not _ARTIFACT_ID.fullmatch(artifact_id)
        or (expected_job is not None and job_id != expected_job)
        or (expected_artifact is not None and artifact_id != expected_artifact)
    ):
        raise UpstreamError(502)

    name = value.get("name")
    media_type = value.get("media_type")
    size = value.get("size")
    sha256 = value.get("sha256")
    repository = value.get("repository_full_name")
    branch = value.get("branch")
    commit = value.get("commit")
    recipe = value.get("recipe")
    if (
        not isinstance(name, str)
        or not name
        or len(name) > 128
        or "/" in name
        or "\\" in name
        or any(ord(char) < 32 for char in name)
        or media_type not in {"application/zip", "application/json"}
        or type(size) is not int
        or not 0 < size <= MAX_ARTIFACT_BYTES
        or not isinstance(sha256, str)
        or not _SHA256.fullmatch(sha256)
        or not isinstance(repository, str)
        or not _REPOSITORY.fullmatch(repository)
        or not isinstance(branch, str)
        or len(branch) > 128
        or not isinstance(commit, str)
        or not _COMMIT.fullmatch(commit)
        or not isinstance(recipe, str)
        or len(recipe) > 128
        or value.get("job_state") != "succeeded"
        or type(value.get("exit_code")) is not int
        or value.get("exit_code") != 0
        or value.get("report_state") != "complete"
        or not _valid_timestamp(value.get("created_at"))
        or not _valid_timestamp(value.get("finished_at"))
    ):
        raise UpstreamError(502)

    project_alias = value.get("project_alias")
    if project_alias is not None and (not isinstance(project_alias, str) or len(project_alias) > 128):
        raise UpstreamError(502)
    cleanup_verified = value.get("cleanup_verified")
    if cleanup_verified is not None and type(cleanup_verified) is not bool:
        raise UpstreamError(502)

    return {
        "job_id": job_id,
        "artifact_id": artifact_id,
        "name": name,
        "media_type": media_type,
        "size": size,
        "sha256": sha256,
        "project_alias": project_alias,
        "repository_full_name": repository,
        "branch": branch,
        "commit": commit,
        "recipe": recipe,
        "job_state": "succeeded",
        "exit_code": 0,
        "report_state": "complete",
        "cleanup_verified": cleanup_verified,
        "created_at": value["created_at"],
        "finished_at": value["finished_at"],
    }


def sanitize_catalog(value: dict) -> dict:
    items = value.get("items")
    next_cursor = value.get("next_cursor")
    observed_at = value.get("observed_at")
    if (
        not isinstance(items, list)
        or len(items) > 100
        or (next_cursor is not None and (not isinstance(next_cursor, str) or len(next_cursor) > 512))
        or not _valid_timestamp(observed_at)
    ):
        raise UpstreamError(502)
    return {
        "items": [sanitize_metadata(item) for item in items],
        "next_cursor": next_cursor,
        "observed_at": observed_at,
    }


def _send_security_headers(handler: BaseHTTPRequestHandler) -> None:
    handler.send_header("Cache-Control", "private, no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'self'",
    )


def _handler_class():
    class CentralHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "CentralArtifacts"
        sys_version = ""

        def log_message(self, format: str, *args) -> None:
            # Never log query strings, user IDs, source tokens, or upstream errors.
            return

        def _send_json(self, status: int, payload: dict, *, head: bool = False, extra: dict[str, str] | None = None) -> None:
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.close_connection = True
            _send_security_headers(self)
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if not head:
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    self.close_connection = True

        def _require_ingress(self) -> str | None:
            user_id = ingress_user(self.client_address[0], self.headers)
            if user_id is None:
                self._send_json(403, {"error": "forbidden"})
            return user_id

        def _require_admin(self, user_id: str) -> AppConfig | None:
            try:
                admin_ids = load_admin_user_ids()
            except AppConfigError:
                self._send_json(503, {"error": "configuration_required"})
                return None
            if not admin_ids:
                self._send_json(503, {"error": "admin_allowlist_unconfigured"})
                return None
            if user_id not in admin_ids:
                self._send_json(403, {"error": "forbidden"})
                return None
            try:
                return load_config()
            except AppConfigError:
                self._send_json(503, {"error": "source_configuration_required"})
                return None

        def _whoami(self, user_id: str) -> None:
            configured = False
            authorized = False
            try:
                admin_ids = load_admin_user_ids()
                configured = bool(admin_ids)
                authorized = user_id in admin_ids
            except AppConfigError:
                pass
            self._send_json(200, {
                "user_id": user_id,
                "admin_allowlist_configured": configured,
                "authorized": authorized,
            })

        def _serve_static(self, name: str) -> None:
            files = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/index.html": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                "/styles.css": ("styles.css", "text/css; charset=utf-8"),
            }
            entry = files.get(name)
            if entry is None:
                self._send_json(404, {"error": "not_found"})
                return
            filename, media_type = entry
            try:
                raw = (WEB_ROOT / filename).read_bytes()
            except OSError:
                self._send_json(500, {"error": "internal_error"})
                return
            self.send_response(200)
            self.send_header("Content-Type", media_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Connection", "close")
            self.close_connection = True
            _send_security_headers(self)
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def _fetch_metadata(self, config: AppConfig, job_id: str, artifact_id: str) -> dict:
            payload = _read_upstream_json(
                config, f"/v1/artifacts/{job_id}/{artifact_id}"
            )
            return sanitize_metadata(
                payload,
                expected_job=job_id,
                expected_artifact=artifact_id,
            )

        def _health(self, config: AppConfig) -> None:
            payload = _read_upstream_json(config, "/v1/health")
            if payload.get("status") != "ok" or payload.get("contract_version") != "1":
                raise UpstreamError(502)
            self._send_json(200, {
                "status": "ok",
                "source": "available",
                "contract_version": "1",
            })

        def _list(self, config: AppConfig, query: str) -> None:
            try:
                values = parse_qs(query, keep_blank_values=True, max_num_fields=20)
            except ValueError:
                self._send_json(400, {"error": "invalid_request"})
                return
            if any(key not in _ALLOWED_FILTERS or len(items) != 1 for key, items in values.items()):
                self._send_json(400, {"error": "invalid_request"})
                return
            try:
                limit = int(values.get("limit", ["50"])[0])
            except (ValueError, TypeError):
                self._send_json(400, {"error": "invalid_request"})
                return
            if not 1 <= limit <= 100:
                self._send_json(400, {"error": "invalid_request"})
                return
            query_values = {key: values[key][0] for key in values}
            query_values["limit"] = str(limit)
            query_string = urlencode(query_values)
            payload = _read_upstream_json(config, "/v1/artifacts", query=query_string)
            self._send_json(200, sanitize_catalog(payload))

        def _metadata(self, config: AppConfig, job_id: str, artifact_id: str) -> None:
            metadata = self._fetch_metadata(config, job_id, artifact_id)
            self._send_json(200, metadata)

        def _download(self, config: AppConfig, job_id: str, artifact_id: str, *, head: bool) -> None:
            if not _DOWNLOAD_SLOT.acquire(blocking=False):
                self._send_json(429, {"error": "rate_limited"}, head=head)
                return
            upstream = None
            headers_sent = False
            try:
                metadata = self._fetch_metadata(config, job_id, artifact_id)
                selected = _parse_range(self.headers.get("Range"), metadata["size"])
                if selected is None:
                    self._send_json(
                        416,
                        {"error": "range_not_satisfiable"},
                        head=head,
                        extra={
                            "Content-Range": f"bytes */{metadata['size']}",
                            "Accept-Ranges": "bytes",
                        },
                    )
                    return

                start, end, expected_status = selected
                expected_length = end - start + 1
                range_header = f"bytes={start}-{end}" if expected_status == 206 else None
                upstream = _open_upstream(
                    config,
                    f"/v1/artifacts/{job_id}/{artifact_id}/download",
                    method="HEAD" if head else "GET",
                    range_header=range_header,
                )
                if upstream.status != expected_status:
                    raise UpstreamError(502)

                upstream_type = upstream.headers.get("Content-Type", "").split(";", 1)[0].strip()
                upstream_length = upstream.headers.get("Content-Length")
                upstream_etag = upstream.headers.get("ETag")
                upstream_ranges = upstream.headers.get("Accept-Ranges")
                upstream_disposition = upstream.headers.get("Content-Disposition", "")
                upstream_cache = {
                    part.strip()
                    for part in upstream.headers.get("Cache-Control", "").lower().split(",")
                }
                upstream_nosniff = upstream.headers.get("X-Content-Type-Options", "").lower()
                expected_disposition = f'attachment; filename="{_safe_filename(metadata["name"])}"'
                expected_range = f"bytes {start}-{end}/{metadata['size']}"
                if (
                    upstream_type != metadata["media_type"]
                    or upstream_length != str(expected_length)
                    or upstream_etag != f'"{metadata["sha256"]}"'
                    or upstream_ranges != "bytes"
                    or upstream_disposition != expected_disposition
                    or not {"private", "no-store"}.issubset(upstream_cache)
                    or upstream_nosniff != "nosniff"
                    or (expected_status == 206 and upstream.headers.get("Content-Range") != expected_range)
                    or (expected_status == 200 and upstream.headers.get("Content-Range") is not None)
                ):
                    raise UpstreamError(502)

                filename = _safe_filename(metadata["name"])
                self.send_response(expected_status)
                self.send_header("Content-Type", metadata["media_type"])
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(expected_length))
                self.send_header("Connection", "close")
                self.close_connection = True
                self.send_header("ETag", f'"{metadata["sha256"]}"')
                self.send_header("Accept-Ranges", "bytes")
                if expected_status == 206:
                    self.send_header("Content-Range", expected_range)
                _send_security_headers(self)
                self.end_headers()
                headers_sent = True

                if head:
                    return

                digest = hashlib.sha256() if expected_status == 200 else None
                remaining = expected_length
                while remaining:
                    block = upstream.read(min(STREAM_BUFFER, remaining))
                    if not block:
                        self.close_connection = True
                        return
                    self.wfile.write(block)
                    if digest is not None:
                        digest.update(block)
                    remaining -= len(block)
                if digest is not None and digest.hexdigest() != metadata["sha256"]:
                    self.close_connection = True
            except UpstreamError as exc:
                if headers_sent:
                    self.close_connection = True
                else:
                    status, code = _map_upstream_status(exc.status)
                    self._send_json(status, {"error": code}, head=head)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True
            except OSError:
                if headers_sent:
                    self.close_connection = True
                else:
                    self._send_json(503, {"error": "source_unavailable"}, head=head)
            except Exception as exc:
                logger.warning("Central request failed (%s).", type(exc).__name__)
                if headers_sent:
                    self.close_connection = True
                else:
                    self._send_json(500, {"error": "internal_error"}, head=head)
            finally:
                try:
                    if upstream is not None:
                        try:
                            upstream.close()
                        except OSError:
                            logger.warning("Upstream response close failed.")
                finally:
                    _DOWNLOAD_SLOT.release()

        def _dispatch(self, *, head: bool = False) -> None:
            if len(self.path) > 4096:
                self._send_json(400, {"error": "invalid_request"}, head=head)
                return
            user_id = self._require_ingress()
            if user_id is None:
                return
            parsed = urlsplit(self.path)
            if parsed.scheme or parsed.netloc or parsed.fragment:
                self._send_json(400, {"error": "invalid_request"}, head=head)
                return
            path = parsed.path

            if not path.startswith("/api/"):
                if head:
                    self._send_json(405, {"error": "method_not_allowed"}, head=True, extra={"Allow": "GET"})
                else:
                    self._serve_static(path)
                return

            if path == "/api/whoami" and not head:
                self._whoami(user_id)
                return

            config = self._require_admin(user_id)
            if config is None:
                return

            if path == "/api/health" and not head:
                self._health(config)
                return
            if path == "/api/artifacts" and not head:
                self._list(config, parsed.query)
                return

            match = re.fullmatch(
                r"/api/artifacts/([0-9a-f]{32})/([a-z0-9][a-z0-9-]{0,63})(/download)?",
                path,
            )
            if not match:
                self._send_json(404, {"error": "not_found"}, head=head)
                return
            job_id, artifact_id, download_suffix = match.groups()
            if download_suffix:
                self._download(config, job_id, artifact_id, head=head)
                return
            if head:
                self._send_json(405, {"error": "method_not_allowed"}, head=True, extra={"Allow": "GET"})
                return
            self._metadata(config, job_id, artifact_id)

        def do_GET(self) -> None:
            try:
                self._dispatch()
            except UpstreamError as exc:
                status, code = _map_upstream_status(exc.status)
                self._send_json(status, {"error": code})
            except AppConfigError as exc:
                self._send_json(503, {"error": exc.code})
            except Exception as exc:
                logger.warning("Central request failed (%s).", type(exc).__name__)
                self._send_json(500, {"error": "internal_error"})

        def do_HEAD(self) -> None:
            try:
                self._dispatch(head=True)
            except UpstreamError as exc:
                status, code = _map_upstream_status(exc.status)
                self._send_json(status, {"error": code}, head=True)
            except AppConfigError as exc:
                self._send_json(503, {"error": exc.code}, head=True)
            except Exception as exc:
                logger.warning("Central request failed (%s).", type(exc).__name__)
                self._send_json(500, {"error": "internal_error"}, head=True)

        def do_POST(self) -> None:
            self._send_json(405, {"error": "method_not_allowed"}, extra={"Allow": "GET, HEAD"})

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST

    return CentralHandler


class CentralHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request, client_address) -> None:
        logger.warning("Central connection failed; client details omitted.")


def serve() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    server = CentralHTTPServer(("0.0.0.0", INGRESS_PORT), _handler_class())
    logger.info("Central Ingress listener ready on port %s.", INGRESS_PORT)
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()

