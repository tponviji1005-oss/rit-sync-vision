"""
Laptop camera demo dashboard backend (backend/app/modules/demo).

A demo run is a real session in the Demo classroom: signed permit, browser camera frames over a
WebSocket, the real AI pipeline, candidates stored for review, teacher-style finalize, audit log.
Demo data never reaches teacher views, and the demo is refused in production.
"""

import json
import threading
import time

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import Settings, production_problems, settings
from backend.app.main import app
from backend.app.modules.camera.runner import capture_manager
from backend.app.modules.demo import scope
from backend.app.modules.users.models import UserRole
from backend.tests.factories import make_classroom, make_subject, make_user, start_session

skimage_data = pytest.importorskip("skimage.data")


def _face_jpeg(noise_seed: int = 0) -> bytes:
    face = cv2.resize(cv2.cvtColor(skimage_data.astronaut(), cv2.COLOR_RGB2BGR), (640, 480))
    rng = np.random.default_rng(noise_seed)
    noisy = np.clip(face.astype(np.int16) + rng.integers(-3, 4, face.shape), 0, 255).astype(np.uint8)
    return cv2.imencode(".jpg", noisy, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


@pytest.fixture
def http():
    return TestClient(app)


@pytest.fixture
def demo_on(monkeypatch, db_session):
    """DEMO_MODE on, with a fresh teacher-role account acting as the demo account."""
    user, headers = make_user(db_session)
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "DEMO_USERNAME", user.username)
    token = headers["Authorization"].split(" ", 1)[1]
    return user, headers, token


@pytest.fixture
def demo_person(http, demo_on):
    """An enrolled Demo person (the public-domain sample face), removed afterwards."""
    _, headers, _ = demo_on
    person = http.post("/api/v1/demo/students", json={"first_name": "Astro", "last_name": "Naut"}, headers=headers)
    assert person.status_code == 201, person.text
    sid = person.json()["student_id"]
    enrolled = http.post(f"/api/v1/demo/students/{sid}/face", data={"consent": "true"},
                         files={"images": ("snap.jpg", _face_jpeg(), "image/jpeg")}, headers=headers)
    assert enrolled.status_code == 200, enrolled.text
    yield sid
    http.delete(f"/api/v1/demo/students/{sid}", headers=headers)


def _wait_idle(timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        from backend.app.modules.demo.service import demo_service
        if demo_service.active_run() is None:
            return
        time.sleep(0.2)


class FrameSender(threading.Thread):
    def __init__(self, ws, interval=0.1):
        super().__init__(daemon=True)
        self.ws, self.interval, self.stop_event = ws, interval, threading.Event()

    def run(self):
        i = 0
        while not self.stop_event.is_set():
            try:
                self.ws.send_bytes(_face_jpeg(i))
            except Exception:
                return
            i += 1
            time.sleep(self.interval)


# ---------------------------------------------------------------- access and configuration

def test_demo_is_off_by_default(http, db_session):
    _, headers = make_user(db_session)
    assert settings.DEMO_MODE is False
    assert http.get("/api/v1/demo/status", headers=headers).status_code == 404


def test_teachers_cannot_use_the_demo(http, db_session, demo_on):
    _, teacher = make_user(db_session)
    for method, path in [("get", "/api/v1/demo/status"), ("post", "/api/v1/demo/runs"),
                         ("post", "/api/v1/demo/students")]:
        kwargs = {"json": {"first_name": "X", "duration_seconds": 30}} if method == "post" else {}
        assert getattr(http, method)(path, headers=teacher, **kwargs).status_code == 403


def test_demo_mode_refused_in_production():
    cfg = Settings(APP_ENV="development", DEMO_MODE=True)
    cfg.APP_ENV, cfg.SECRET_KEY, cfg.DEBUG = "production", "x" * 40, False
    cfg.CORS_ORIGINS, cfg.TEMPLATE_ENCRYPTION_KEY = "https://app.example.edu", "k" * 40
    assert any("DEMO_MODE" in p for p in production_problems(cfg))
    cfg.DEMO_MODE = False
    assert production_problems(cfg) == []


def test_demo_sign_in_is_off_by_default(http, db_session):
    assert http.get("/api/v1/auth/demo").json() == {"enabled": False}
    assert http.post("/api/v1/auth/demo-login").status_code == 404


def test_demo_sign_in_needs_no_password_and_gives_the_demo_account(http, demo_on):
    user, _, _ = demo_on
    assert http.get("/api/v1/auth/demo").json() == {"enabled": True}
    r = http.post("/api/v1/auth/demo-login")
    assert r.status_code == 200, r.text
    me = http.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.json()["username"] == user.username
    assert me.json()["role"] == UserRole.TEACHER.value


def test_demo_sign_in_unavailable_without_the_account(http, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "DEMO_USERNAME", "no-such-demo-account")
    assert http.get("/api/v1/auth/demo").json() == {"enabled": False}
    assert http.post("/api/v1/auth/demo-login").status_code == 404


def test_demo_sign_in_never_hands_out_an_admin_or_inactive_account(http, db_session, monkeypatch):
    admin, _ = make_user(db_session, role=UserRole.ADMIN)
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "DEMO_USERNAME", admin.username)
    assert http.post("/api/v1/auth/demo-login").status_code == 404

    teacher, _ = make_user(db_session)
    teacher.is_active = False
    db_session.commit()
    monkeypatch.setattr(settings, "DEMO_USERNAME", teacher.username)
    assert http.post("/api/v1/auth/demo-login").status_code == 404


def test_enrollment_needs_consent(http, demo_on):
    _, headers, _ = demo_on
    sid = http.post("/api/v1/demo/students", json={"first_name": "No"}, headers=headers).json()["student_id"]
    assert sid.startswith("DEMO-")
    resp = http.post(f"/api/v1/demo/students/{sid}/face",
                     files={"images": ("snap.jpg", _face_jpeg(), "image/jpeg")}, headers=headers)
    assert resp.status_code == 400
    assert http.delete(f"/api/v1/demo/students/{sid}", headers=headers).status_code == 204


# ---------------------------------------------------------------- isolation from teacher views

def test_demo_data_never_reaches_teacher_views(http, db_session, demo_on, demo_person):
    demo_user, demo_headers, _ = demo_on
    _, teacher = make_user(db_session)
    status = http.get("/api/v1/demo/status", headers=demo_headers).json()
    demo_room = status["classroom"]["id"]
    assert any(p["student_id"] == demo_person and p["is_enrolled"] for p in status["roster"])

    # Teacher lists show no Demo classroom, subject or person
    assert all(c["room_number"] != "DEMO" for c in http.get("/api/v1/classrooms/?limit=500", headers=teacher).json())
    assert all(s["subject_code"] != "DEMO" for s in http.get("/api/v1/subjects/?limit=500", headers=teacher).json())
    assert all(not s["student_id"].startswith("DEMO-")
               for s in http.get("/api/v1/students/?limit=1000", headers=teacher).json())
    # The demo account sees only demo entries
    assert all(s["student_id"].startswith("DEMO-")
               for s in http.get("/api/v1/students/?limit=1000", headers=demo_headers).json())

    # Nobody else can run sessions in the Demo classroom, and the demo account nowhere else
    subject = status["subject"]["id"]
    resp = http.post("/api/v1/sessions/", json={"classroom_id": demo_room, "subject_id": subject}, headers=teacher)
    assert resp.status_code == 403
    resp = http.post("/api/v1/sessions/", json={"classroom_id": make_classroom(db_session).id,
                                                "subject_id": make_subject(db_session).id}, headers=demo_headers)
    assert resp.status_code == 403

    # A real session's review list never contains Demo people
    sess = start_session(http, teacher, make_classroom(db_session).id, make_subject(db_session).id)
    review = http.get(f"/api/v1/attendance/sessions/{sess['session_id']}", headers=teacher).json()
    assert all(not r["student_institutional_id"].startswith("DEMO-") for r in review["records"])


# ---------------------------------------------------------------- the full demo flow

def test_full_demo_run_over_browser_camera(http, db_session, demo_on, demo_person):
    _wait_idle()
    demo_user, headers, token = demo_on
    other = http.post("/api/v1/demo/students", json={"first_name": "Not", "last_name": "Here"}, headers=headers)
    other_id = other.json()["student_id"]

    run = http.post("/api/v1/demo/runs", json={"duration_seconds": 30}, headers=headers)
    assert run.status_code == 201, run.text
    code, permit = run.json()["session_id"], run.json()["permit_token"]

    frames, states, matched = [], [], False
    with http.websocket_connect(f"/api/v1/demo/runs/{code}/stream") as ws:
        ws.send_text(json.dumps({"type": "start", "token": token, "permit_token": permit}))
        assert json.loads(ws.receive_text())["type"] == "ready"
        sender = FrameSender(ws)
        sender.start()
        stop_sent = False
        done = None
        deadline = time.time() + 90
        while time.time() < deadline:
            msg = json.loads(ws.receive_text())
            if msg["type"] == "frame":
                frames.append(msg)
                labels = [f["label"] for f in msg["faces"]]
                if any(lab["state"] == "MATCHED" and lab["student_id"] == demo_person and lab["enough_evidence"]
                       for lab in labels):
                    matched = True
                if matched and len(frames) >= 15 and not stop_sent:
                    ws.send_text(json.dumps({"type": "stop"}))
                    stop_sent = True
            elif msg["type"] == "state":
                states.append(msg["capture"]["state"])
            elif msg["type"] == "done":
                done = msg
                break
        sender.stop_event.set()
        sender.join(2)

    assert done is not None, "the run did not finish"
    assert matched, "the enrolled demo person was never recognized live"
    assert done["capture"]["state"] == "STOPPED" and done["capture"]["camera_kind"] == "browser"
    assert done["capture"]["stored"]["present_candidates"] >= 1
    stats = done["stats"]
    assert stats["recognized_students"] == 1 and stats["recognized"][0]["student_id"] == demo_person
    assert stats["frames_processed"] >= 15 and stats["frame_width"] == 640
    assert "CAPTURING" in states
    box = frames[-1]["faces"][0]["bbox"]
    assert box["width"] > 0 and box["height"] > 0

    # Review with the normal attendance API: only Demo people, NOT_OBSERVED never ABSENT
    review = http.get(f"/api/v1/attendance/sessions/{code}", headers=headers).json()
    by_id = {r["student_institutional_id"]: r for r in review["records"]}
    assert set(by_id) == {s["student_id"] for s in http.get("/api/v1/demo/status", headers=headers).json()["roster"]}
    assert by_id[demo_person]["status"] == "PRESENT_CANDIDATE"
    assert by_id[other_id]["status"] == "NOT_OBSERVED"

    fin = http.post(f"/api/v1/attendance/sessions/{code}/finalize",
                    json={"decisions": [{"student_id": demo_person, "status": "PRESENT"},
                                        {"student_id": other_id, "status": "ABSENT"}]}, headers=headers)
    assert fin.status_code == 200, fin.text
    review = http.get(f"/api/v1/attendance/sessions/{code}", headers=headers).json()
    assert review["finalized_present"] == 1 and review["finalized_absent"] == 1

    # Run status endpoint and audit trail
    status = http.get(f"/api/v1/demo/runs/{code}", headers=headers).json()
    assert status["capture"]["state"] == "STOPPED" and status["stats"]["recognized_students"] == 1
    from backend.app.modules.audit_logs.models import AuditLog
    actions = {a.action for a in db_session.query(AuditLog).filter(AuditLog.entity_id == code)}
    assert {"CAPTURE_STARTED", "CAPTURE_FINISHED", "ATTENDANCE_FINALIZED"} <= actions
    http.delete(f"/api/v1/demo/students/{other_id}", headers=headers)


def test_stream_refuses_a_bad_permit(http, demo_on):
    _wait_idle()
    _, headers, token = demo_on
    code = http.post("/api/v1/demo/runs", json={"duration_seconds": 30}, headers=headers).json()["session_id"]
    with http.websocket_connect(f"/api/v1/demo/runs/{code}/stream") as ws:
        ws.send_text(json.dumps({"type": "start", "token": token, "permit_token": "forged"}))
        msg = json.loads(ws.receive_text())
    assert msg["type"] == "error" and msg["status"] == 403
    assert capture_manager.get(code) is None


def test_stream_refuses_a_teacher_token(http, db_session, demo_on):
    _wait_idle()
    _, headers, _ = demo_on
    _, teacher = make_user(db_session)
    run = http.post("/api/v1/demo/runs", json={"duration_seconds": 30}, headers=headers).json()
    with http.websocket_connect(f"/api/v1/demo/runs/{run['session_id']}/stream") as ws:
        ws.send_text(json.dumps({"type": "start", "token": teacher["Authorization"].split()[1],
                                 "permit_token": run["permit_token"]}))
        msg = json.loads(ws.receive_text())
    assert msg["type"] == "error" and msg["status"] == 403
    assert capture_manager.get(run["session_id"]) is None


def test_browser_closing_mid_run_is_a_camera_fault(http, demo_on, demo_person):
    _wait_idle()
    _, headers, token = demo_on
    run = http.post("/api/v1/demo/runs", json={"duration_seconds": 30}, headers=headers).json()
    code = run["session_id"]
    with http.websocket_connect(f"/api/v1/demo/runs/{code}/stream") as ws:
        ws.send_text(json.dumps({"type": "start", "token": token, "permit_token": run["permit_token"]}))
        assert json.loads(ws.receive_text())["type"] == "ready"
        sender = FrameSender(ws)
        sender.start()
        seen = 0
        while seen < 8:
            if json.loads(ws.receive_text())["type"] == "frame":
                seen += 1
        sender.stop_event.set()
        sender.join(2)
    job = capture_manager.get(code)
    assert job is not None and job.done.wait(30)
    status = job.to_status()
    assert status.state == "FAILED"
    assert "CAMERA_DISCONNECTED" in status.fault_reasons
    review = http.get(f"/api/v1/attendance/sessions/{code}", headers=headers).json()
    assert all(r["status"] != "PRESENT_CANDIDATE" for r in review["records"])  # downgraded to review
