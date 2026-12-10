"""
Phase 6 hardening: production configuration, migrations, login throttling, headers, CORS,
template key handling.
"""

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import Settings, settings
from backend.app.core.rate_limit import login_throttle
from backend.app.main import app
from backend.tests.factories import PASSWORD, make_user

REPO = Path(__file__).resolve().parents[2]
STRONG = {
    "APP_ENV": "production",
    "SECRET_KEY": "s" * 40,
    "DEBUG": False,
    "CORS_ORIGINS": "https://attendance.example.edu",
    "TEMPLATE_ENCRYPTION_KEY": "t" * 40,
}


# ---------------------------------------------------------------- production configuration

def test_safe_production_config_is_accepted():
    assert Settings(**STRONG).APP_ENV == "production"


@pytest.mark.parametrize("override,message", [
    ({"SECRET_KEY": "change-this-secret-key-in-production"}, "Insecure SECRET_KEY"),
    ({"SECRET_KEY": "short"}, "at least 32"),
    ({"DEBUG": True}, "DEBUG must be False"),
    ({"CORS_ORIGINS": "*"}, "CORS_ORIGINS"),
    ({"TEMPLATE_ENCRYPTION_KEY": ""}, "TEMPLATE_ENCRYPTION_KEY"),
])
def test_unsafe_production_config_is_refused(override, message):
    with pytest.raises(ValueError, match=message):
        Settings(**{**STRONG, **override})


def test_development_defaults_still_work():
    assert Settings(APP_ENV="development").DEBUG is True


# ---------------------------------------------------------------- migrations

def _alembic(db_url: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args], cwd=REPO, capture_output=True, text=True,
        env={**__import__("os").environ, "DATABASE_URL": db_url},
    )


def test_migrations_match_the_models(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    up = _alembic(url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    check = _alembic(url, "check")  # fails if the models differ from the migrated schema
    assert check.returncode == 0, check.stdout + check.stderr
    down = _alembic(url, "downgrade", "base")
    assert down.returncode == 0, down.stderr


def test_production_refuses_an_unmigrated_database(tmp_path):
    code = (
        "import os;"
        "from backend.app.database.session import init_db;"
        "init_db()"
    )
    env = {**__import__("os").environ, **{k: str(v) for k, v in STRONG.items()},
           "DATABASE_URL": f"sqlite:///{tmp_path / 'p.db'}"}
    result = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, env=env)
    assert result.returncode != 0 and "alembic upgrade head" in result.stderr
    assert _alembic(env["DATABASE_URL"], "upgrade", "head").returncode == 0
    ok = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, env=env)
    assert ok.returncode == 0, ok.stderr


# ---------------------------------------------------------------- login throttling

def test_login_is_throttled_after_repeated_failures(db_session, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILURES", 3)
    user, _ = make_user(db_session)
    http = TestClient(app)
    login_throttle.succeeded(user.username, "testclient")
    for _ in range(3):
        assert http.post("/api/v1/auth/login", json={"username": user.username, "password": "wrong-pass"}).status_code == 401
    blocked = http.post("/api/v1/auth/login", json={"username": user.username, "password": PASSWORD})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    login_throttle.succeeded(user.username, "testclient")  # window passed / admin reset
    assert http.post("/api/v1/auth/login", json={"username": user.username, "password": PASSWORD}).status_code == 200


def test_successful_login_resets_the_counter(db_session, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILURES", 3)
    user, _ = make_user(db_session)
    http = TestClient(app)
    for _ in range(2):
        http.post("/api/v1/auth/login", json={"username": user.username, "password": "wrong-pass"})
    assert http.post("/api/v1/auth/login", json={"username": user.username, "password": PASSWORD}).status_code == 200
    for _ in range(2):
        http.post("/api/v1/auth/login", json={"username": user.username, "password": "wrong-pass"})
    assert http.post("/api/v1/auth/login", json={"username": user.username, "password": PASSWORD}).status_code == 200


def test_token_lifetime_follows_settings(db_session, monkeypatch):
    import time

    from backend.app.core.security import create_access_token, decode_access_token

    monkeypatch.setattr(settings, "ACCESS_TOKEN_EXPIRE_MINUTES", 30)
    exp = decode_access_token(create_access_token({"sub": "x"}))["exp"]
    assert 29 * 60 <= exp - time.time() <= 30 * 60 + 5


# ---------------------------------------------------------------- headers and CORS

def test_security_headers():
    r = TestClient(app).get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store"


def test_wildcard_cors_never_sends_credentials():
    r = TestClient(app).options("/api/v1/health", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "GET",
    })
    assert r.headers.get("access-control-allow-credentials") != "true"


# ---------------------------------------------------------------- template key from settings

def test_template_key_comes_from_settings(monkeypatch):
    import hashlib

    from backend.app.modules.face_registration.service import FaceRegistrationService

    monkeypatch.setattr(settings, "TEMPLATE_ENCRYPTION_KEY", "k" * 40)
    svc = FaceRegistrationService()
    assert svc.protector.using_dev_key is False
    assert svc.protector.key == hashlib.sha256(("k" * 40).encode()).digest()
