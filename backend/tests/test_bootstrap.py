"""
First-admin bootstrap: a fresh install must offer a way to log in.
"""

import pytest
from fastapi.testclient import TestClient

from backend.app.core import bootstrap
from backend.app.core.config import settings
from backend.app.main import app
from backend.tests.factories import unique


def test_create_admin_and_login(db_session):
    name = unique("boot_")
    user = bootstrap.create_admin(db_session, name, "StrongPass123!", f"{name}@test.rit.edu")
    assert getattr(user.role, "value", user.role) == "admin"
    resp = TestClient(app).post("/api/v1/auth/login", json={"username": name, "password": "StrongPass123!"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["access_token"]


def test_create_admin_rejects_short_password(db_session):
    with pytest.raises(ValueError):
        bootstrap.create_admin(db_session, unique("boot_"), "short", "x@test.rit.edu")


def test_create_admin_rejects_duplicate(db_session):
    name = unique("boot_")
    bootstrap.create_admin(db_session, name, "StrongPass123!", f"{name}@test.rit.edu")
    with pytest.raises(ValueError):
        bootstrap.create_admin(db_session, name, "StrongPass123!", f"{name}2@test.rit.edu")


def test_first_admin_skipped_when_not_configured(db_session, monkeypatch):
    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", "")
    assert bootstrap.ensure_first_admin(db_session) is None


def test_first_admin_only_when_no_users_exist(db_session, monkeypatch):
    name = unique("first_")
    monkeypatch.setattr(settings, "FIRST_ADMIN_USERNAME", name)
    monkeypatch.setattr(settings, "FIRST_ADMIN_PASSWORD", "StrongPass123!")
    monkeypatch.setattr(settings, "FIRST_ADMIN_EMAIL", f"{name}@test.rit.edu")

    from backend.app.modules.users.repository import user_repository

    if user_repository.list_users(db_session, skip=0, limit=1):
        # Users already exist in the shared test database: bootstrap must not add another
        assert bootstrap.ensure_first_admin(db_session) is None
    else:
        assert bootstrap.ensure_first_admin(db_session).username == name
        assert bootstrap.ensure_first_admin(db_session) is None
