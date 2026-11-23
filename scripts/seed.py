#!/usr/bin/env python
"""Seed the first tenant + owner. No demo/fake data. Idempotent: does nothing if any user exists.

Env: AURORA_SEED_EMAIL (default admin@example.com), AURORA_SEED_PASSWORD (>=10 chars; if unset a random one is
generated and printed ONCE), AURORA_SEED_NAME, AURORA_SEED_TENANT. Roles are built in (contracts/rbac.py); listed only.
Run from repo root: .venv/bin/python scripts/seed.py
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")  # relative sqlite/data paths resolve exactly like `make api`

import importlib  # noqa: E402

from aurora.config import Settings  # noqa: E402
from aurora.contracts.rbac import DEFAULT_ROLE_PERMISSIONS  # noqa: E402
from aurora.core_auth import service as auth  # noqa: E402
from aurora.db import Base, make_engine, make_session_factory, session_scope  # noqa: E402
from aurora.modules import MODULES  # noqa: E402


def main() -> int:
    settings = Settings()
    for spec in MODULES:  # register every table before create_all
        name = spec.name
        try:
            importlib.import_module(f"aurora.{name}.models")
        except ModuleNotFoundError as e:
            if e.name != f"aurora.{name}.models":
                print(f"ERROR importing {name}.models: {e}", file=sys.stderr)
                return 1
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    email = os.environ.get("AURORA_SEED_EMAIL", "admin@example.com")
    password = os.environ.get("AURORA_SEED_PASSWORD")
    generated = password is None
    if generated:
        password = secrets.token_urlsafe(18)
    if len(password) < 10:
        print("ERROR: AURORA_SEED_PASSWORD must be >= 10 chars", file=sys.stderr)
        return 1
    with session_scope(make_session_factory(engine)) as db:
        user = auth.bootstrap_admin(db, email=email, password=password,
                                    display_name=os.environ.get("AURORA_SEED_NAME", "Administrator"),
                                    tenant_name=os.environ.get("AURORA_SEED_TENANT", "Aurora"))
    print("Built-in roles: " + ", ".join(sorted(DEFAULT_ROLE_PERMISSIONS)))
    if user is None:
        print("Users already exist; nothing seeded.")
    else:
        print(f"Seeded owner: {email}")
        if generated:
            print(f"Generated password (shown once): {password}")
    engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
