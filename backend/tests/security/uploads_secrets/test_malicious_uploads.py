"""Malicious upload handling through the real HTTP API (no network)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from aurora.config import Settings
from fastapi.testclient import TestClient

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def up(c: TestClient, name: str, data: bytes, ctype: str = "application/octet-stream"):  # noqa: ANN201
    return c.post("/api/v1/uploads", files={"file": (name, data, ctype)})


def _stored_files(settings: Settings) -> list[Path]:
    root = settings.object_storage_path
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


@pytest.mark.parametrize("name", ["../../../etc/passwd.txt", "..\\..\\win\\evil.txt", "/abs/path/x.txt",
                                  "a/../../b.txt"])
def test_traversal_names_are_sanitised_and_stay_in_root(authed_client: TestClient, settings: Settings, name: str) -> None:
    r = up(authed_client, name, b"hello world")
    assert r.status_code == 201, r.text
    body = r.json()
    for bad in ("/", "\\", "..", "\x00"):
        assert bad not in body["filename"]
    root = settings.object_storage_path.resolve()
    files = _stored_files(settings)
    assert files and all(root in p.resolve().parents for p in files)
    assert not (settings.data_dir.parent / "etc").exists()


def test_polyglot_png_named_txt_rejected(authed_client: TestClient, settings: Settings) -> None:
    r = up(authed_client, "pic.txt", PNG, "text/plain")
    assert r.status_code in (415, 422), r.text
    assert _stored_files(settings) == []


def test_html_script_claiming_png_rejected(authed_client: TestClient, settings: Settings) -> None:
    r = up(authed_client, "x.png", b"<html><script>alert(1)</script></html>", "image/png")
    assert r.status_code in (415, 422), r.text
    assert _stored_files(settings) == []


@pytest.mark.parametrize("name", ["a.html", "a.svg", "a.exe", "a.php", "a.js", "a.sh", "a.png.exe", "x.txt\x00.exe"])
def test_dangerous_extensions_rejected(authed_client: TestClient, name: str) -> None:
    assert up(authed_client, name, b"plain text body", "text/plain").status_code in (415, 422)


def test_pdf_with_text_extension_and_elf_rejected(authed_client: TestClient) -> None:
    assert up(authed_client, "a.txt", b"%PDF-1.4\n...").status_code in (415, 422)
    assert up(authed_client, "a.txt", b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 20).status_code in (415, 422)


def test_zip_bomb_rejected_without_expansion(authed_client: TestClient, settings: Settings) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bomb.txt", b"\x00" * (50 * 1024 * 1024))
    data = buf.getvalue()
    assert len(data) < settings.max_upload_bytes  # small on the wire, huge when expanded
    for name in ("bomb.zip", "bomb.txt", "bomb.png"):
        assert up(authed_client, name, data, "application/zip").status_code in (415, 422)
    assert _stored_files(settings) == []


def test_oversize_rejected_413(authed_client: TestClient, settings: Settings) -> None:
    data = b"a" * (settings.max_upload_bytes + 1)
    r = up(authed_client, "big.txt", data, "text/plain")
    assert r.status_code == 413, r.text
    assert _stored_files(settings) == []


def test_empty_upload_rejected(authed_client: TestClient) -> None:
    assert up(authed_client, "e.txt", b"", "text/plain").status_code == 422


def test_download_is_attachment_nosniff_and_octet_stream(authed_client: TestClient) -> None:
    uid = up(authed_client, "note.md", b"# hi <script>alert(1)</script>").json()["id"]
    r = authed_client.get(f"/api/v1/uploads/{uid}/content")
    assert r.status_code == 200
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-type"].startswith("application/octet-stream")


def test_upload_id_traversal_in_path_not_found(authed_client: TestClient) -> None:
    for p in ("../../etc/passwd", "..%2f..%2fetc%2fpasswd"):
        assert authed_client.get(f"/api/v1/uploads/{p}/content").status_code in (404, 422)
