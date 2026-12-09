"""
End-to-end attendance loop over HTTP (fastapi TestClient, real AI engine):

admin registers a student and enrolls a face -> teacher starts a session -> AI capture runs
in the background on a recorded clip -> candidates are stored -> teacher reviews and finalizes
-> audit log and CSV report reflect it. NOT_OBSERVED is never turned into ABSENT.
"""

import time
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.main import app
from backend.app.modules.ai_processing.service import ai_service
from backend.app.modules.camera.runner import capture_manager
from backend.app.modules.face_registration.models import FaceTemplate
from backend.app.modules.users.models import UserRole
from backend.tests.factories import make_classroom, make_subject, make_user, start_session, unique

skimage_data = pytest.importorskip("skimage.data")


def _face_bgr() -> np.ndarray:
    return cv2.cvtColor(skimage_data.astronaut(), cv2.COLOR_RGB2BGR)  # public-domain sample image


def _jpeg(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


@pytest.fixture
def http():
    return TestClient(app)


@pytest.fixture
def video_dir(tmp_path, monkeypatch):
    """Point storage/ at a temp dir so the test clip never lands in the real storage folder."""
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path))
    d = tmp_path / "videos"
    d.mkdir()
    return d


def _write_clip(path: Path, frame: np.ndarray, seconds: int = 30, fps: int = 5) -> None:
    h, w = frame.shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (w, h))
    for _ in range(seconds * fps):
        writer.write(frame)
    writer.release()


def _student(http, admin_headers, student_id=None):
    sid = student_id or unique("STU")
    resp = http.post(
        "/api/v1/students/",
        json={"student_id": sid, "first_name": "Test", "last_name": "Student"},
        headers=admin_headers,
    )
    assert resp.status_code == 201, resp.text
    return sid


def _wait(session_code: str, timeout: float = 120.0):
    job = capture_manager.get(session_code)
    assert job is not None
    assert job.done.wait(timeout), "capture did not finish in time"
    return job


def test_full_attendance_loop(http, db_session, video_dir):
    _, admin = make_user(db_session, UserRole.ADMIN)
    _, teacher = make_user(db_session)

    # 1. Register and enroll a student (image is never stored)
    seen = _student(http, admin)
    enroll = http.post(
        f"/api/v1/students/{seen}/face",
        files={"images": ("face.jpg", _jpeg(_face_bgr()), "image/jpeg")},
        headers=admin,
    )
    assert enroll.status_code == 200, enroll.text
    assert enroll.json()["is_enrolled"] is True
    assert "encoder=" not in enroll.text and "embedding" not in enroll.text
    unseen = _student(http, admin)  # on the roster, never in the clip

    # 2. Teacher starts a session and the AI capture on a recorded clip
    _write_clip(video_dir / "class.avi", _face_bgr())
    sess = start_session(http, teacher, make_classroom(db_session).id, make_subject(db_session).id)
    code, permit = sess["session_id"], sess["active_permit"]["permit_token"]
    start = http.post(
        f"/api/v1/sessions/{code}/capture",
        json={"permit_token": permit, "camera_source": "class.avi", "duration_seconds": 30},
        headers=teacher,
    )
    assert start.status_code == 202, start.text
    job = _wait(code)

    status = http.get(f"/api/v1/sessions/{code}/capture", headers=teacher).json()
    assert status["state"] == "COMPLETED", status
    assert status["frames_processed"] > 0
    assert status["stored"]["present_candidates"] >= 1

    # 3. Review: the enrolled student is a candidate, the unseen one is NOT_OBSERVED (never ABSENT)
    summary = http.get(f"/api/v1/attendance/sessions/{code}", headers=teacher).json()
    by_id = {r["student_institutional_id"]: r for r in summary["records"]}
    assert by_id[seen]["status"] == "PRESENT_CANDIDATE"
    assert by_id[seen]["is_finalized"] is False
    assert by_id[unseen]["status"] == "NOT_OBSERVED"

    # 4. Teacher finalizes
    fin = http.post(
        f"/api/v1/attendance/sessions/{code}/finalize",
        json={"decisions": [{"student_id": seen, "status": "PRESENT"}]},
        headers=teacher,
    )
    assert fin.status_code == 200, fin.text

    # 5. A later AI run never overwrites a teacher decision
    from backend.app.modules.attendance.ai_integration import ai_observation_service
    from backend.app.modules.sessions.repository import session_repository

    counts = ai_observation_service.ingest_ai_result(
        db_session, session_repository.get_by_session_id(db_session, session_id=code), job.result
    )
    assert counts["skipped_finalized"] >= 1

    # 6. Audit log and CSV report
    logs = http.get(f"/api/v1/audit-logs/?entity_id={code}", headers=admin).json()
    actions = {entry["action"] for entry in logs}
    assert {"CAPTURE_STARTED", "CAPTURE_FINISHED", "ATTENDANCE_FINALIZED"} <= actions
    csv_resp = http.get(f"/api/v1/reports/sessions/{code}/csv", headers=teacher)
    assert csv_resp.status_code == 200
    assert csv_resp.headers["content-type"].startswith("text/csv")
    assert f"{seen},Test Student,PRESENT,yes" in csv_resp.text
    assert f"{unseen},Test Student,NOT_OBSERVED,no" in csv_resp.text

    report = http.get(f"/api/v1/reports/students/{seen}", headers=teacher).json()
    assert report["finalized_present"] == 1 and report["attendance_rate"] == 1.0

    # Privacy: no video or image was written anywhere by the capture itself
    assert sorted(p.name for p in video_dir.parent.rglob("*") if p.is_file()) == ["class.avi"]

    # Clean up: revoke so other tests do not match this face
    assert http.delete(f"/api/v1/students/{seen}/face", headers=admin).status_code == 200


def test_enrollment_rejects_image_without_face(http, db_session):
    _, admin = make_user(db_session, UserRole.ADMIN)
    sid = _student(http, admin)
    blank = np.full((480, 640, 3), 128, dtype=np.uint8)
    resp = http.post(
        f"/api/v1/students/{sid}/face", files={"images": ("x.jpg", _jpeg(blank), "image/jpeg")}, headers=admin
    )
    assert resp.status_code == 422
    assert http.get(f"/api/v1/students/{sid}/face", headers=admin).json()["is_enrolled"] is False


def test_enrollment_rejects_non_image(http, db_session):
    _, admin = make_user(db_session, UserRole.ADMIN)
    sid = _student(http, admin)
    resp = http.post(
        f"/api/v1/students/{sid}/face", files={"images": ("x.txt", b"not an image", "text/plain")}, headers=admin
    )
    assert resp.status_code == 400


def test_revoke_wipes_template(http, db_session):
    _, admin = make_user(db_session, UserRole.ADMIN)
    _, teacher = make_user(db_session)
    sid = _student(http, admin)
    assert http.post(
        f"/api/v1/students/{sid}/face", files={"images": ("f.jpg", _jpeg(_face_bgr()), "image/jpeg")}, headers=admin
    ).status_code == 200
    assert http.delete(f"/api/v1/students/{sid}/face", headers=teacher).status_code == 403  # admin only
    assert http.delete(f"/api/v1/students/{sid}/face", headers=admin).json()["is_enrolled"] is False
    db_session.expire_all()
    rows = db_session.query(FaceTemplate).all()
    assert all(r.encrypted_record == "{}" for r in rows if not r.is_active)
    assert http.get(f"/api/v1/students/{sid}/face", headers=admin).json()["is_enrolled"] is False


def test_capture_requires_valid_permit(http, db_session):
    _, teacher = make_user(db_session)
    sess = start_session(http, teacher, make_classroom(db_session).id, make_subject(db_session).id)
    resp = http.post(
        f"/api/v1/sessions/{sess['session_id']}/capture",
        json={"permit_token": "forged", "camera_source": "synthetic"},
        headers=teacher,
    )
    assert resp.status_code == 403
    assert capture_manager.get(sess["session_id"]) is None


def test_capture_rejects_arbitrary_file_paths(http, db_session, video_dir):
    _, teacher = make_user(db_session)
    sess = start_session(http, teacher, make_classroom(db_session).id, make_subject(db_session).id)
    for bad in ["/etc/passwd", "../../requirements.txt"]:
        resp = http.post(
            f"/api/v1/sessions/{sess['session_id']}/capture",
            json={"permit_token": sess["active_permit"]["permit_token"], "camera_source": bad},
            headers=teacher,
        )
        assert resp.status_code == 400, bad


def test_only_one_capture_at_a_time(http, db_session):
    _, teacher = make_user(db_session)
    sess = start_session(http, teacher, make_classroom(db_session).id, make_subject(db_session).id)
    assert ai_service.capture_lock.acquire(blocking=False)
    try:
        resp = http.post(
            f"/api/v1/sessions/{sess['session_id']}/capture",
            json={"permit_token": sess["active_permit"]["permit_token"], "camera_source": "synthetic"},
            headers=teacher,
        )
        assert resp.status_code == 409
    finally:
        ai_service.capture_lock.release()


def test_synthetic_capture_with_teacher_stop(http, db_session):
    _, teacher = make_user(db_session)
    sess = start_session(http, teacher, make_classroom(db_session).id, make_subject(db_session).id)
    code = sess["session_id"]
    assert http.post(f"/api/v1/sessions/{code}/capture/stop", headers=teacher).status_code == 404
    start = http.post(
        f"/api/v1/sessions/{code}/capture",
        json={"permit_token": sess["active_permit"]["permit_token"], "camera_source": "synthetic"},
        headers=teacher,
    )
    assert start.status_code == 202
    stop = http.post(f"/api/v1/sessions/{code}/capture/stop", headers=teacher)
    assert stop.status_code == 200
    job = _wait(code)
    assert job.state in ("STOPPED", "COMPLETED")  # a fast synthetic run may finish before the stop lands
    assert http.get(f"/api/v1/sessions/{code}/capture", headers=teacher).json()["state"] == job.state
