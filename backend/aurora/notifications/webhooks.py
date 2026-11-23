"""Webhook delivery: HMAC-SHA256 signed JSON, SSRF guard on every delivery, vetted-IP pinning, no redirects.
`resolve` and `send` are module-level seams so tests run the real validation against a local stub transport."""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

from ..config import Settings

ALLOWED_PORTS = {80, 443, 8080, 8443}
TIMEOUT_S = 5.0
_BLOCKED_NAMES = {"localhost", "metadata.google.internal", "metadata", "instance-data"}
_BLOCKED_SUFFIXES = (".localhost", ".internal", ".local", ".localdomain")


class Blocked(Exception):
    """Refused by the SSRF policy (status `blocked_ssrf`)."""


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str
    port: int
    path: str


@dataclass(frozen=True)
class Result:
    status: str  # delivered | failed | blocked_ssrf
    http_status: int | None = None
    detail: str = ""


def _fernet(settings: Settings) -> Fernet:
    if settings.encryption_key:
        return Fernet(settings.encryption_key.encode())
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"aurora-webhook-secrets|{settings.secret_key}".encode()).digest()))


def encrypt_secret(settings: Settings, secret: str) -> str:
    return _fernet(settings).encrypt(secret.encode()).decode()


def decrypt_secret(settings: Settings, token: str) -> str | None:
    try:
        return _fernet(settings).decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def is_public(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped is not None:
        a = a.ipv4_mapped
    return a.is_global and not a.is_multicast


def parse_url(url: str, settings: Settings) -> Target:
    """Syntactic + literal-address validation (used at create time and again on every delivery)."""
    if len(url) > 500 or any(ord(c) < 33 or ord(c) == 127 for c in url):
        raise Blocked("invalid URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise Blocked("invalid URL") from exc
    if parts.scheme not in ("http", "https"):
        raise Blocked("only http and https are allowed")
    if parts.username or parts.password:
        raise Blocked("credentials in URL are not allowed")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise Blocked("missing host")
    allow_private = settings.webhook_allow_private_hosts
    try:
        ipaddress.ip_address(host)
        if not allow_private and not is_public(host):
            raise Blocked("host is a non-public address")
    except ValueError:
        if not allow_private and (host in _BLOCKED_NAMES or host.endswith(_BLOCKED_SUFFIXES)):
            raise Blocked("host name is not allowed") from None
    port = port or (443 if parts.scheme == "https" else 80)
    if not allow_private and port not in ALLOWED_PORTS:
        raise Blocked("port not allowed")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return Target(parts.scheme, host, port, path)


def resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(i[4][0]) for i in infos))


def send(t: Target, ip: str, headers: dict[str, str], body: bytes) -> int:
    """POST to the vetted IP (never re-resolves). Returns the HTTP status."""

    class _Conn(http.client.HTTPConnection):
        def connect(self) -> None:
            sock = socket.create_connection((ip, t.port), timeout=TIMEOUT_S)
            self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=t.host) if t.scheme == "https" else sock

    conn = _Conn(t.host, t.port, timeout=TIMEOUT_S)
    try:
        conn.request("POST", t.path, body=body, headers=headers)
        resp = conn.getresponse()
        resp.read(1024)
        return resp.status
    finally:
        conn.close()


def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def deliver(settings: Settings, url: str, secret: str, event_id: str, payload: dict[str, object]) -> Result:
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True, default=str).encode()
    ts = str(int(time.time()))
    headers = {"Content-Type": "application/json", "User-Agent": "aurora-webhook/1", "X-Aurora-Event-Id": event_id,
               "X-Aurora-Timestamp": ts, "X-Aurora-Signature": sign(secret, ts, body), "Connection": "close"}
    try:
        t = parse_url(url, settings)
        ips = resolve(t.host, t.port)
        if not ips:
            return Result("failed", None, "host did not resolve")
        if not settings.webhook_allow_private_hosts and any(not is_public(ip) for ip in ips):
            raise Blocked("host resolves to a non-public address")
        code = send(t, ips[0], headers, body)
    except Blocked as exc:
        return Result("blocked_ssrf", None, str(exc))
    except (OSError, http.client.HTTPException) as exc:
        return Result("failed", None, f"request failed: {type(exc).__name__}")
    if 200 <= code < 300:
        return Result("delivered", code, "")
    return Result("failed", code, f"HTTP {code}" + (" (redirects are not followed)" if 300 <= code < 400 else ""))
