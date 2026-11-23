"""Chunked Fernet file encryption. The key is derived from AURORA_ENCRYPTION_KEY / SECRET_KEY and never stored in a file.

Format: MAGIC | repeated [4-byte big-endian length | Fernet token(flag byte | 8-byte index | data)]; the last chunk has
flag=1 (authenticated end marker, so truncation, reordering and trailing data are detected).
"""

from __future__ import annotations

import base64
import hashlib
import struct
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from ..config import Settings
from ..errors import AppError, Conflict

MAGIC = b"AURBK1\n"
CHUNK = 1024 * 1024


def backup_fernet(settings: Settings) -> Fernet:
    if settings.encryption_key:
        try:
            raw = settings.encryption_key.encode()
            return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"aurora-backups|" + raw).digest()))
        except ValueError as exc:  # pragma: no cover - sha256 digest is always valid
            raise AppError("Invalid encryption key") from exc
    seed = f"aurora-backups|{settings.secret_key}".encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed).digest()))


def is_encrypted_file(path: Path) -> bool:
    with path.open("rb") as f:
        return f.read(len(MAGIC)) == MAGIC


def encrypt_file(src: Path, dst: Path, f: Fernet) -> None:
    with src.open("rb") as r, dst.open("wb") as w:
        w.write(MAGIC)
        idx = 0
        while True:
            data = r.read(CHUNK)
            final = len(data) < CHUNK
            token = f.encrypt(bytes([1 if final else 0]) + struct.pack(">Q", idx) + data)
            w.write(struct.pack(">I", len(token)) + token)
            idx += 1
            if final:
                break


def decrypt_file(src: Path, dst: Path, f: Fernet) -> None:
    try:
        with src.open("rb") as r, dst.open("wb") as w:
            if r.read(len(MAGIC)) != MAGIC:
                raise Conflict("Backup file is not an encrypted Aurora backup", code="backup_corrupt")
            idx = 0
            while True:
                head = r.read(4)
                if len(head) != 4:
                    raise Conflict("Backup file is truncated", code="backup_corrupt")
                plain = f.decrypt(r.read(struct.unpack(">I", head)[0]))
                if struct.unpack(">Q", plain[1:9])[0] != idx:
                    raise Conflict("Backup chunks are out of order", code="backup_corrupt")
                w.write(plain[9:])
                idx += 1
                if plain[0] == 1:
                    if r.read(1):
                        raise Conflict("Backup file has trailing data", code="backup_corrupt")
                    return
    except InvalidToken as exc:
        raise Conflict("Backup cannot be decrypted (wrong key or corrupted file)", code="backup_undecryptable") from exc


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as r:
        for block in iter(lambda: r.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()
