"""Blob backends: local filesystem (fully implemented) and S3-compatible (SigV4 over httpx; stub-tested only).

Backends deal in opaque, already tenant-prefixed keys and raw bytes. Nothing here logs credentials, signed headers or
URLs with query strings; errors carry only the HTTP status.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import os
import tempfile
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, urlsplit

import httpx

from ..errors import NotFound, Unavailable


class BlobBackend(Protocol):
    name: str

    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...  # raises NotFound
    def delete(self, key: str) -> None: ...  # idempotent


class LocalBackend:
    name = "local"

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise NotFound("Object not found")  # traversal attempt or tampered key
        return p

    def put(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.chmod(tmp, 0o600)
            os.replace(tmp, p)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def get(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as exc:
            raise NotFound("Object data is missing from storage") from exc

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


# ---- SigV4 -------------------------------------------------------------------------------------------------------
def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def sigv4_headers(*, method: str, host: str, path: str, region: str, access_key: str, secret_key: str,
                  payload_sha256: str, now: dt.datetime, query: str = "", service: str = "s3",
                  extra_headers: dict[str, str] | None = None) -> dict[str, str]:
    """Return the headers (incl. Authorization) for an S3 request. `path` must already be percent-encoded."""
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    day = amz_date[:8]
    headers = {"host": host, "x-amz-content-sha256": payload_sha256, "x-amz-date": amz_date}
    headers.update({k.lower(): " ".join(v.split()) for k, v in (extra_headers or {}).items()})
    names = sorted(headers)
    canonical_headers = "".join(f"{n}:{headers[n]}\n" for n in names)
    signed = ";".join(names)
    canonical = "\n".join([method, path, query, canonical_headers, signed, payload_sha256])
    scope = f"{day}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    k = _hmac(_hmac(_hmac(_hmac(("AWS4" + secret_key).encode(), day), region), service), "aws4_request")
    sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    out = dict(headers)
    out["authorization"] = f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed}, Signature={sig}"
    return out


class S3Backend:
    """S3-compatible object store. UNVERIFIED against a real endpoint: only exercised with a local stub transport."""

    name = "s3"

    def __init__(self, *, endpoint_url: str, bucket: str, region: str, access_key: str, secret_key: str,
                 path_style: bool = True, transport: httpx.BaseTransport | None = None, timeout: float = 30.0) -> None:
        u = urlsplit(endpoint_url)
        if u.scheme not in ("http", "https") or not u.netloc:
            raise Unavailable("S3 endpoint URL is invalid")
        self._scheme, self._host = u.scheme, u.netloc
        self._bucket, self._region = bucket, region
        self._ak, self._sk = access_key, secret_key
        self._path_style = path_style
        self._client = httpx.Client(transport=transport, timeout=timeout, follow_redirects=False)

    def _target(self, key: str) -> tuple[str, str, str]:
        enc = quote(key, safe="/~")
        if self._path_style:
            host, path = self._host, f"/{quote(self._bucket, safe='')}/{enc}"
        else:
            host, path = f"{self._bucket}.{self._host}", f"/{enc}"
        return f"{self._scheme}://{host}{path}", host, path

    def _request(self, method: str, key: str, data: bytes = b"", content_type: str | None = None) -> httpx.Response:
        url, host, path = self._target(key)
        extra = {"content-type": content_type} if content_type else None
        headers = sigv4_headers(method=method, host=host, path=path, region=self._region, access_key=self._ak,
                                secret_key=self._sk, payload_sha256=hashlib.sha256(data).hexdigest(),
                                now=dt.datetime.now(dt.UTC), extra_headers=extra)
        headers.pop("host")  # httpx sets Host itself (same value as signed)
        try:
            return self._client.request(method, url, content=data if data else None, headers=headers)
        except httpx.HTTPError as exc:
            raise Unavailable("S3 endpoint is unreachable", details={"error": type(exc).__name__}) from None

    @staticmethod
    def _fail(r: httpx.Response, what: str) -> Unavailable:
        return Unavailable(f"S3 {what} failed", details={"status": r.status_code})

    def put(self, key: str, data: bytes, content_type: str) -> None:
        r = self._request("PUT", key, data, content_type)
        if r.status_code not in (200, 201, 204):
            raise self._fail(r, "put")

    def get(self, key: str) -> bytes:
        r = self._request("GET", key)
        if r.status_code == 404:
            raise NotFound("Object data is missing from storage")
        if r.status_code != 200:
            raise self._fail(r, "get")
        return r.content

    def delete(self, key: str) -> None:
        r = self._request("DELETE", key)
        if r.status_code not in (200, 204, 404):
            raise self._fail(r, "delete")
