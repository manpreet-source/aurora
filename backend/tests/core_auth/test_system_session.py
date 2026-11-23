"""Un-tenanted work (login/refresh/token resolution) runs on the optional privileged system engine (RLS support)."""

from __future__ import annotations

from pathlib import Path

from aurora.config import Settings
from aurora.main import create_app
from fastapi.testclient import TestClient

BASE = dict(env="test", secret_key="test-secret-key-0123456789-abcdefghijklmnop", log_level="WARNING", strict_modules=False)


def test_default_system_factory_is_the_app_factory(app) -> None:  # noqa: ANN001
    assert app.state.system_session_factory is app.state.session_factory


def test_separate_system_engine_serves_auth_flow(tmp_path: Path) -> None:
    db = tmp_path / "rls.db"
    s = Settings(_env_file=None, database_url=f"sqlite:///{db}", database_system_url=f"sqlite:///{db}",
                 data_dir=tmp_path / "data", **BASE)
    app = create_app(s)
    assert app.state.system_session_factory is not app.state.session_factory
    with TestClient(app, raise_server_exceptions=False) as c:
        body = {"email": "sys@example.com", "password": "Correct-Horse-9!", "display_name": "Sys", "tenant_name": "SysCo"}
        assert c.post("/api/v1/auth/register", json=body).status_code == 201
        r = c.post("/api/v1/auth/login", json={"email": body["email"], "password": body["password"]})
        assert r.status_code == 200
        assert c.get("/api/v1/auth/me").status_code == 200  # token resolution (system) + tenant read (app engine)
        assert c.post("/api/v1/auth/login", json={"email": body["email"], "password": "wrong-password-1"}).status_code == 401
