"""Credential-free preflight for a declared HTTPS n8n origin.
A 401/403 proves only a verified TLS response, not API identity or permissions.
Never follows redirects or supplies a key. No fallback to HTTP.
"""
import http.client
import re
import socket
import ssl
from urllib.parse import urlsplit

PATH = "/api/v1/credentials/schema/httpHeaderAuth"


def probe(origin, *, connect_host=None, ca=None, timeout=5):
    target = urlsplit(origin)
    if (target.scheme != "https" or not target.hostname or target.path not in ("", "/")
            or target.username is not None or target.password is not None
            or target.query or target.fragment):
        raise ValueError("N8N_TLS_ORIGIN_INVALID")
    host = connect_host or target.hostname
    if not re.fullmatch(r"[a-zA-Z0-9.-]{1,253}", host):
        raise ValueError("N8N_TLS_HOST_INVALID")
    port = target.port or 443
    context = ssl.create_default_context(cafile=ca)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    connection = http.client.HTTPSConnection(target.hostname, port, timeout=timeout, context=context)
    connection._create_connection = lambda address, timeout, source_address: socket.create_connection(
        (host, port), timeout, source_address)
    try:
        connection.request("GET", PATH, headers={"Accept": "application/json"})
        response = connection.getresponse()
        # Do not read or return the response body, certificate or headers.
        status = response.status
        return {"tls_verified": True, "http_status": status,
                "auth_required_observed": status in (401, 403), "api_identity_verified": False}
    except ssl.SSLCertVerificationError:
        return {"tls_verified": False, "reason": "CERTIFICATE_REJECTED"}
    except (OSError, http.client.HTTPException):
        return {"tls_verified": False, "reason": "TRANSPORT_UNAVAILABLE"}
    finally:
        connection.close()
