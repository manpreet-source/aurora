"""Secrets + URL safety: Fernet encryption of API keys and base_url validation (SSRF-ish ranges)."""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import socket
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

from aurora.config import Settings, get_settings_cached
from aurora.errors import AppError, BadRequest

_BLOCKED_HOSTS = {"metadata.google.internal", "metadata", "instance-data"}
_settings: Settings | None = None


def configure(settings: Settings) -> None:
    global _settings
    _settings = settings


def _cfg() -> Settings:
    return _settings or get_settings_cached()


def fernet(settings: Settings | None = None) -> Fernet:
    s = settings or _cfg()
    if s.encryption_key:
        try:
            return Fernet(s.encryption_key.encode())
        except ValueError as exc:
            raise AppError("AURORA_ENCRYPTION_KEY is not a valid Fernet key") from exc
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"aurora-provider-keys|{s.secret_key}".encode()).digest()))


def encrypt_secret(value: str) -> str:
    return fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise AppError("Stored provider API key cannot be decrypted (encryption key changed?)",
                       code="internal_error") from exc


def _blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved


def validate_base_url(url: str) -> str:
    """http/https only; link-local/metadata rejected; localhost and private LAN allowed."""
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BadRequest("base_url must be an http(s) URL with a host")
    if parts.username or parts.password:
        raise BadRequest("base_url must not embed credentials; use api_key")
    host = parts.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS:
        raise BadRequest("base_url host is not allowed (cloud metadata)")
    is_literal = True
    try:
        literals = [ipaddress.ip_address(host)]
    except ValueError:
        is_literal, literals = False, []
        try:
            infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
            literals = [ipaddress.ip_address(str(i[4][0]).split("%")[0]) for i in infos]
        except (socket.gaierror, ValueError, UnicodeError):
            pass  # unresolved now (offline provider is legitimate); connection test reports the real state
    # Hostnames: platform resolvers may add scope-local IPv6 (e.g. localhost -> fe80::1%lo0), so a name is rejected
    # when any IPv4 answer is blocked or every answer is. Literal IPs are always checked strictly.
    if is_literal:
        blocked = any(_blocked_ip(ip) for ip in literals)
    else:
        blocked = bool(literals) and (all(_blocked_ip(ip) for ip in literals)
                                      or any(_blocked_ip(ip) for ip in literals if ip.version == 4))
    if blocked:
        raise BadRequest("base_url resolves to a link-local/reserved address, which is not allowed")
    return url.rstrip("/")
