"""SSRF-safe, allowlisted, redirect-free HTTP GET. Resolution and socket opening are module-level seams so tests can
stub the transport while the validation logic (the security-relevant part) runs for real."""

from __future__ import annotations

import contextlib
import http.client
import ipaddress
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

MAX_URL_LEN = 2048
ALLOWED_PORTS = {80, 443}
TEXT_TYPES = ("text/", "application/json", "application/xml", "application/xhtml", "application/ld+json")


class Blocked(Exception):
    """Request refused by egress/SSRF policy (maps to status `blocked`)."""


class FetchFailed(Exception):
    pass


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str
    port: int
    path: str


def host_allowed(host: str, allowlist: list[str]) -> bool:
    h = host.lower().rstrip(".")
    for entry in allowlist:
        e = entry.strip().lower().rstrip(".")
        if e and (h == e or h.endswith("." + e)):
            return True
    return False


def parse_url(url: str, allowlist: list[str]) -> Target:
    if len(url) > MAX_URL_LEN or any(ord(c) < 33 or ord(c) == 127 for c in url):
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
    try:
        ipaddress.ip_address(host)
        raise Blocked("IP-literal hosts are not allowed")
    except ValueError:
        pass
    if not allowlist:
        raise Blocked("egress allowlist is empty: all hosts are denied")
    if not host_allowed(host, allowlist):
        raise Blocked(f"host '{host}' is not on the egress allowlist")
    default = 443 if parts.scheme == "https" else 80
    port = port or default
    if port not in ALLOWED_PORTS:
        raise Blocked("port not allowed")
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return Target(parts.scheme, host, port, path)


def is_public(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped is not None:
        a = a.ipv4_mapped
    return a.is_global and not a.is_multicast


DNS_TIMEOUT = 5.0


def resolve(host: str, port: int) -> list[str]:
    """getaddrinfo has no timeout of its own: run it in a daemon thread and give up after DNS_TIMEOUT seconds."""
    timeout = DNS_TIMEOUT
    box: dict[str, object] = {}

    def work() -> None:
        try:
            box["infos"] = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            box["err"] = exc

    th = threading.Thread(target=work, name="aurora-dns", daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        raise FetchFailed("DNS resolution timed out")
    if "err" in box:
        raise FetchFailed(f"DNS resolution failed: {box['err']}") from box["err"]  # type: ignore[misc]
    return list(dict.fromkeys(str(i[4][0]) for i in box["infos"]))  # type: ignore[attr-defined]


def open_socket(scheme: str, host: str, ip: str, port: int, timeout: float) -> socket.socket:
    sock = socket.create_connection((ip, port), timeout=timeout)
    if scheme == "https":
        return ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    return sock


class _PinnedConn(http.client.HTTPConnection):
    def __init__(self, t: Target, ip: str, timeout: float) -> None:
        super().__init__(t.host, t.port, timeout=timeout)
        self._t, self._ip, self._to = t, ip, timeout
        self.raw: socket.socket | None = None  # http.client drops .sock on will_close; the watchdog needs it

    def connect(self) -> None:
        self.sock = self.raw = open_socket(self._t.scheme, self._t.host, self._ip, self._t.port, self._to)


def fetch(url: str, allowlist: list[str], *, timeout: float, max_bytes: int) -> dict[str, object]:
    t = parse_url(url, allowlist)
    deadline = time.monotonic() + timeout  # TOTAL wall-clock budget for resolve + connect + headers + body
    ips = resolve(t.host, t.port)
    if not ips:
        raise FetchFailed("host did not resolve")
    bad = [ip for ip in ips if not is_public(ip)]
    if bad:  # any non-public answer taints the host (DNS rebinding / split-horizon)
        raise Blocked("host resolves to a non-public address")
    conn = _PinnedConn(t, ips[0], max(0.1, deadline - time.monotonic()))  # vetted IP, never re-resolve

    def expire() -> None:  # watchdog: slow-drip responses are cut at the total deadline
        sock = conn.raw
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
            with contextlib.suppress(OSError):
                sock.close()

    watchdog = threading.Timer(max(0.1, deadline - time.monotonic()), expire)
    watchdog.daemon = True
    watchdog.start()
    try:
        conn.request("GET", t.path, headers={"User-Agent": "aurora-tool/1", "Accept": "text/*, application/json",
                                             "Accept-Encoding": "identity", "Connection": "close"})
        resp = conn.getresponse()
        if 300 <= resp.status < 400:
            raise FetchFailed(f"HTTP {resp.status}: redirects are not followed")
        if resp.status >= 400:
            raise FetchFailed(f"HTTP {resp.status}")
        ctype = (resp.getheader("Content-Type") or "").split(";")[0].strip().lower()
        if not ctype.startswith(TEXT_TYPES):
            raise FetchFailed(f"unsupported content type '{ctype or 'unknown'}'")
        data = resp.read(max_bytes + 1)
        if time.monotonic() > deadline:
            raise FetchFailed("request exceeded the total deadline")
    except (OSError, http.client.HTTPException) as exc:
        raise FetchFailed(f"request failed: {type(exc).__name__}") from exc
    finally:
        watchdog.cancel()
        conn.close()
    truncated = len(data) > max_bytes
    return {"url": url, "status": resp.status, "content_type": ctype, "truncated": truncated,
            "text": data[:max_bytes].decode("utf-8", errors="replace")}
