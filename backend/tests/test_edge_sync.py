"""
Edge -> central server synchronization, end to end over real HTTP.

A real central server runs in a subprocess (RUN_MODE=server, its own database). This test process
plays the edge device (RUN_MODE=edge): teacher decisions go to the outbox, survive an outage,
are delivered once the server is reachable, replays are harmless, and conflicts are surfaced.
"""

import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.main import app
from backend.app.modules.classrooms.repository import classroom_repository
from backend.app.modules.edge_sync.client import EdgeSyncClient
from backend.app.modules.edge_sync.models import OutboxEvent, OutboxStatus
from backend.app.modules.edge_sync.outbox import status_summary
from backend.app.modules.students.repository import student_repository
from backend.app.modules.subjects.repository import subject_repository
from backend.app.modules.users.models import UserRole
from backend.tests.factories import make_classroom, make_subject, make_user, start_session, unique

REPO = Path(__file__).resolve().parents[2]
SYNC_USER, SYNC_PASS = "edge-sync", "SyncPass123!"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def central(tmp_path_factory):
    port = _free_port()
    db = tmp_path_factory.mktemp("central") / "central.db"
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db}",
        "RUN_MODE": "server",
        "FIRST_ADMIN_USERNAME": SYNC_USER,
        "FIRST_ADMIN_PASSWORD": SYNC_PASS,
        "FIRST_ADMIN_EMAIL": "sync@central.edu",
        "APP_ENV": "test",
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--port", str(port), "--log-level", "warning"],
        cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                if httpx.get(f"{url}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.25)
        else:
            pytest.fail("central server did not start")
        token = httpx.post(f"{url}/api/v1/auth/login", json={"username": SYNC_USER, "password": SYNC_PASS}).json()["access_token"]
        yield url, {"Authorization": f"Bearer {token}"}
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@pytest.fixture
def edge(monkeypatch, central):
    url, _ = central
    monkeypatch.setattr(settings, "RUN_MODE", "edge")
    monkeypatch.setattr(settings, "DEVICE_ID", unique("edge-"))
    monkeypatch.setattr(settings, "SYNC_SERVER_URL", url)
    return url


def _world(db, central_url, admin_headers):
    """Same classroom, subject and students on the edge (local DB) and on the central server."""
    room, code = unique("RM-"), unique("SUB-")
    students = [unique("STU"), unique("STU")]
    classroom = classroom_repository.create(db, {"room_number": room, "name": "Edge Room", "capacity": 30, "is_active": True})
    subject = subject_repository.create(db, {"subject_code": code, "name": "Edge Subject", "department": "CSE", "is_active": True})
    for sid in students:
        student_repository.create(db, {"student_id": sid, "first_name": "Edge", "last_name": "Student", "is_active": True})
    with httpx.Client(base_url=central_url, headers=admin_headers) as c:
        assert c.post("/api/v1/classrooms/", json={"room_number": room, "name": "Edge Room", "capacity": 30}).status_code == 201
        assert c.post("/api/v1/subjects/", json={"subject_code": code, "name": "Edge Subject"}).status_code == 201
        for sid in students:
            assert c.post("/api/v1/students/", json={"student_id": sid, "first_name": "Edge", "last_name": "Student"}).status_code == 201
    return classroom, subject, students


def _make_due(db):
    for ev in db.query(OutboxEvent).filter(OutboxEvent.status == OutboxStatus.PENDING):
        ev.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()


def _events(db, session_code):
    db.expire_all()
    return db.query(OutboxEvent).filter(OutboxEvent.session_code == session_code).all()


def test_edge_decisions_reach_the_central_server(db_session, central, edge):
    central_url, central_admin = central
    classroom, subject, (seen, unseen) = _world(db_session, central_url, central_admin)
    _, teacher = make_user(db_session)
    http = TestClient(app)

    sess = http.post("/api/v1/sessions/", json={"classroom_id": classroom.id, "subject_id": subject.id}, headers=teacher).json()
    code = sess["session_id"]
    fin = http.post(f"/api/v1/attendance/sessions/{code}/finalize", headers=teacher, json={"decisions": [
        {"student_id": seen, "status": "PRESENT"}, {"student_id": unseen, "status": "ABSENT", "notes": "teacher checked"},
    ]})
    assert fin.status_code == 200, fin.text

    events = _events(db_session, code)
    assert [e.kind for e in events] == ["SESSION", "ATTENDANCE", "ATTENDANCE"]
    assert all(e.status == OutboxStatus.PENDING for e in events)

    # 1. Server unreachable: everything stays queued, with backoff
    offline = EdgeSyncClient(f"http://127.0.0.1:{_free_port()}", SYNC_USER, SYNC_PASS)
    stats = offline.push_once(db_session)
    assert stats["retry"] == 3
    events = _events(db_session, code)
    assert all(e.status == OutboxStatus.PENDING and e.attempts == 1 and e.next_attempt_at for e in events)
    assert offline.push_once(db_session)["retry"] == 0  # not due yet: backoff respected

    # 2. Server back: session registered, both decisions delivered
    _make_due(db_session)
    client = EdgeSyncClient(central_url, SYNC_USER, SYNC_PASS)
    stats = client.push_once(db_session)
    assert stats["sessions"] == 1 and stats["synced"] == 2, stats
    assert all(e.status == OutboxStatus.SYNCED for e in _events(db_session, code))

    summary = httpx.get(f"{central_url}/api/v1/attendance/sessions/{code}", headers=central_admin).json()
    by_id = {r["student_institutional_id"]: r for r in summary["records"]}
    assert by_id[seen]["status"] == "PRESENT" and by_id[seen]["is_finalized"] is True
    assert by_id[unseen]["status"] == "ABSENT" and by_id[unseen]["is_finalized"] is True

    # 3. Replay of everything (e.g. ack lost): idempotent, no duplicates on the server
    for e in _events(db_session, code):
        e.status = OutboxStatus.PENDING
    db_session.commit()
    stats = client.push_once(db_session)
    assert stats["synced"] == 2 and stats["conflict"] == 0
    again = httpx.get(f"{central_url}/api/v1/attendance/sessions/{code}", headers=central_admin).json()
    assert again["finalized_present"] == 1 and again["finalized_absent"] == 1

    # 4. A different decision for the same student is a conflict for a person, never an overwrite
    record_id = next(r["id"] for r in http.get(f"/api/v1/attendance/sessions/{code}", headers=teacher).json()["records"]
                     if r["student_institutional_id"] == unseen)
    fix = http.put(f"/api/v1/attendance/records/{record_id}", headers=teacher,
                   json={"status": "PRESENT", "notes": "arrived late, verified"})
    assert fix.status_code == 200
    stats = client.push_once(db_session)
    assert stats["conflict"] == 1
    assert any(p["status"] == "CONFLICT" for p in status_summary(db_session)["needs_attention"])
    still = httpx.get(f"{central_url}/api/v1/attendance/sessions/{code}", headers=central_admin).json()
    assert {r["student_institutional_id"]: r["status"] for r in still["records"]}[unseen] == "ABSENT"


def test_no_outbox_outside_edge_mode(db_session, monkeypatch):
    monkeypatch.setattr(settings, "RUN_MODE", "standalone")
    http = TestClient(app)
    _, admin = make_user(db_session, UserRole.ADMIN)
    _, teacher = make_user(db_session)
    sid = unique("STU")
    http.post("/api/v1/students/", json={"student_id": sid, "first_name": "A", "last_name": "B"}, headers=admin)
    sess = start_session(http, teacher, make_classroom(db_session).id, make_subject(db_session).id)
    http.post(f"/api/v1/attendance/sessions/{sess['session_id']}/finalize", headers=teacher,
              json={"decisions": [{"student_id": sid, "status": "PRESENT"}]})
    assert _events(db_session, sess["session_id"]) == []


def test_central_server_refuses_captures(central):
    url, admin = central
    resp = httpx.post(f"{url}/api/v1/sessions/ANY/capture", headers=admin, json={"permit_token": "x"})
    assert resp.status_code == 409
    assert httpx.get(f"{url}/api/v1/health").json()["run_mode"] == "server"


def test_sync_status_endpoint(db_session, edge):
    _, teacher = make_user(db_session)
    body = TestClient(app).get("/api/v1/edge/sync-status", headers=teacher).json()
    assert body["run_mode"] == "edge" and set(body["counts"]) >= {"PENDING", "SYNCED", "CONFLICT", "REJECTED"}
