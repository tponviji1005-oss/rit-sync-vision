"""
Security tests for /api/v1/ai/*: authentication and capture-permit enforcement.
The camera must never be opened without a valid, active permit for the caller's own session.
"""

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.modules.ai_processing.service import ai_service
from backend.app.modules.users.models import UserRole
from backend.tests.factories import make_classroom, make_subject, make_user, start_session
from shared.schemas import AIProcessingResult


@pytest.fixture
def http():
    return TestClient(app)


@pytest.fixture
def camera_calls(monkeypatch):
    """Replace the real capture with a recorder, so tests prove whether a camera would open."""
    calls = []

    def fake_execute(session_context, **kwargs):
        calls.append(session_context.session_id)
        return AIProcessingResult(
            session_id=session_context.session_id,
            total_frames_processed=1,
            total_tracks_detected=0,
            processing_time_ms=1.0,
        )

    monkeypatch.setattr(ai_service, "execute_session", fake_execute)
    return calls


def _payload(session_id: str, permit: str) -> dict:
    return {
        "session_context": {
            "session_id": session_id,
            "class_id": "CSE-A",
            "subject_id": "CS101",
            "teacher_id": "T1",
            "permit_id": permit,
            "duration_seconds": 30,
        },
        "camera_source": "synthetic",
        "roster_student_ids": ["S1"],
    }


def test_ai_health_requires_login(http):
    assert http.get("/api/v1/ai/health").status_code == 401


def test_ai_health_with_login(http, db_session):
    _, headers = make_user(db_session)
    resp = http.get("/api/v1/ai/health", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["model_ready"] is True


def test_process_session_requires_login(http, camera_calls):
    resp = http.post("/api/v1/ai/process-session", json=_payload("SES-X", "P"))
    assert resp.status_code == 401
    assert camera_calls == []


def test_fake_permit_is_refused_before_camera_opens(http, db_session, camera_calls):
    _, headers = make_user(db_session)
    resp = http.post("/api/v1/ai/process-session", json=_payload("SES-X", "P"), headers=headers)
    assert resp.status_code == 403
    assert camera_calls == []


def test_valid_permit_runs_capture(http, db_session, camera_calls):
    _, headers = make_user(db_session)
    sess = start_session(http, headers, make_classroom(db_session).id, make_subject(db_session).id)
    token = sess["active_permit"]["permit_token"]
    resp = http.post(
        "/api/v1/ai/process-session", json=_payload(sess["session_id"], token), headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert camera_calls == [sess["session_id"]]


def test_permit_for_another_session_is_refused(http, db_session, camera_calls):
    _, headers = make_user(db_session)
    subject_id = make_subject(db_session).id
    a = start_session(http, headers, make_classroom(db_session).id, subject_id)
    b = start_session(http, headers, make_classroom(db_session).id, subject_id)
    resp = http.post(
        "/api/v1/ai/process-session",
        json=_payload(b["session_id"], a["active_permit"]["permit_token"]),
        headers=headers,
    )
    assert resp.status_code == 403
    assert camera_calls == []


def test_teacher_cannot_use_another_teachers_permit(http, db_session, camera_calls):
    _, owner = make_user(db_session)
    _, intruder = make_user(db_session)
    sess = start_session(http, owner, make_classroom(db_session).id, make_subject(db_session).id)
    resp = http.post(
        "/api/v1/ai/process-session",
        json=_payload(sess["session_id"], sess["active_permit"]["permit_token"]),
        headers=intruder,
    )
    assert resp.status_code == 403
    assert camera_calls == []


def test_admin_can_run_any_session(http, db_session, camera_calls):
    _, teacher = make_user(db_session)
    _, admin = make_user(db_session, UserRole.ADMIN)
    sess = start_session(http, teacher, make_classroom(db_session).id, make_subject(db_session).id)
    resp = http.post(
        "/api/v1/ai/process-session",
        json=_payload(sess["session_id"], sess["active_permit"]["permit_token"]),
        headers=admin,
    )
    assert resp.status_code == 200, resp.text


def test_completed_session_permit_is_refused(http, db_session, camera_calls):
    _, headers = make_user(db_session)
    sess = start_session(http, headers, make_classroom(db_session).id, make_subject(db_session).id)
    done = http.post(f"/api/v1/sessions/{sess['session_id']}/complete", headers=headers)
    assert done.status_code == 200, done.text
    resp = http.post(
        "/api/v1/ai/process-session",
        json=_payload(sess["session_id"], sess["active_permit"]["permit_token"]),
        headers=headers,
    )
    assert resp.status_code == 403
    assert camera_calls == []


def test_hardware_view_requires_login_and_redacts(http, db_session, monkeypatch):
    from backend.app.core.config import settings

    assert http.get("/api/v1/ai/hardware").status_code == 401
    monkeypatch.setattr(settings, "CAMERA_URI", "sim://?dark=0.5")
    _, headers = make_user(db_session)
    body = http.get("/api/v1/ai/hardware", headers=headers).json()
    assert body["device"]["healthy"] is True and body["device"]["driver"] == "sim"
    assert {"usb", "rtsp", "csi", "sim", "synthetic", "file"} <= set(body["drivers"])
    monkeypatch.setattr(settings, "CAMERA_URI", "rtsp://admin:hunter2@10.0.0.9/stream")
    assert "hunter2" not in http.get("/api/v1/ai/hardware", headers=headers).text
