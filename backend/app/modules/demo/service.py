"""
RIT Sync Vision - Laptop camera demo: fixtures, runs and live statistics.

A demo run is a real capture session in the Demo classroom. It gets the same signed permit, runs
the same capture runner and AI pipeline, and stores its candidates through the same attendance
ingest as a teacher capture. The only differences are the camera (the browser camera driver) and
the live view: each processed frame's boxes and labels are summarised here and pushed to the
demo dashboard. Nothing here holds pixels.
"""

import threading
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import HTTPException, status

from backend.app.modules.demo import scope

MAX_DEMO_STUDENTS = 50
DEMO_SESSION_MINUTES = 30


# ---------------------------------------------------------------- live statistics

class LiveRunStats:
    """Running counters for one demo run, built from the pipeline's per-frame payloads."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self._lock = threading.Lock()
        self.frames = 0
        self.faces_now = 0
        self.max_faces_in_frame = 0
        self.face_observations = 0
        self.usable_observations = 0
        self.quality_rejections: Counter = Counter()
        self.track_ids = set()
        self.unknown_tracks = set()
        self.review_tracks = set()
        self.recognized: Dict[str, Dict[str, Any]] = {}
        self.frame_ms_total = 0.0
        self.elapsed_ms = 0.0
        self.frame_width: Optional[int] = None
        self.frame_height: Optional[int] = None

    def update(self, payload: Dict[str, Any]) -> None:
        faces = payload.get("faces") or []
        with self._lock:
            self.frames += 1
            self.faces_now = len(faces)
            self.max_faces_in_frame = max(self.max_faces_in_frame, len(faces))
            self.frame_ms_total += float(payload.get("frame_processing_ms") or 0.0)
            self.elapsed_ms = float(payload.get("elapsed_ms") or self.elapsed_ms)
            self.frame_width = payload.get("frame_width") or self.frame_width
            self.frame_height = payload.get("frame_height") or self.frame_height
            for f in faces:
                self.face_observations += 1
                tid = f.get("track_id")
                self.track_ids.add(tid)
                if f.get("usable"):
                    self.usable_observations += 1
                else:
                    for reason in f.get("quality_reasons") or ["INSUFFICIENT_QUALITY"]:
                        self.quality_rejections[reason] += 1
                label = f.get("label") or {}
                if not label.get("enough_evidence"):
                    continue
                state = label.get("state")
                if state == "MATCHED" and label.get("student_id"):
                    sid = label["student_id"]
                    entry = self.recognized.setdefault(sid, {
                        "student_id": sid,
                        "student_name": label.get("student_name"),
                        "first_seen_ms": self.elapsed_ms,
                        "frames_seen": 0,
                        "best_confidence": 0.0,
                    })
                    entry["frames_seen"] += 1
                    entry["best_confidence"] = max(entry["best_confidence"], float(label.get("confidence") or 0.0))
                    self.unknown_tracks.discard(tid)
                    self.review_tracks.discard(tid)
                elif state == "UNKNOWN":
                    self.unknown_tracks.add(tid)
                elif state == "NEEDS_REVIEW":
                    self.review_tracks.add(tid)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            seconds = self.elapsed_ms / 1000.0
            return {
                "session_id": self.session_id,
                "frames_processed": self.frames,
                "faces_in_frame": self.faces_now,
                "max_faces_in_frame": self.max_faces_in_frame,
                "face_observations": self.face_observations,
                "usable_observations": self.usable_observations,
                "tracks": len(self.track_ids),
                "recognized_students": len(self.recognized),
                "unknown_tracks": len(self.unknown_tracks),
                "needs_review_tracks": len(self.review_tracks),
                "quality_rejections": dict(self.quality_rejections),
                "recognized": sorted(self.recognized.values(), key=lambda r: r["first_seen_ms"]),
                "frames_per_second": round(self.frames / seconds, 2) if seconds > 0 else 0.0,
                "avg_frame_ms": round(self.frame_ms_total / self.frames, 1) if self.frames else 0.0,
                "elapsed_ms": round(self.elapsed_ms, 1),
                "frame_width": self.frame_width,
                "frame_height": self.frame_height,
            }


class DemoRun:
    """One demo run: its stream, statistics and live listeners (the dashboard's WebSocket)."""

    def __init__(self, session_id: str, owner_id: int, duration_seconds: int):
        self.session_id = session_id
        self.stream_id = session_id  # SES-XXXXXXXX: valid as a browser stream id
        self.owner_id = owner_id
        self.duration_seconds = duration_seconds
        self.created_at = datetime.now(timezone.utc)
        self.stats = LiveRunStats(session_id)
        self._listeners: List[Callable[[Dict[str, Any]], None]] = []
        self._lock = threading.Lock()
        self._last_stats_push = 0.0

    def add_listener(self, fn: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            self._listeners.append(fn)

    def remove_listener(self, fn: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            if fn in self._listeners:
                self._listeners.remove(fn)

    def on_frame(self, payload: Dict[str, Any]) -> None:
        """Called from the capture thread for every processed frame."""
        self.stats.update(payload)
        message: Dict[str, Any] = {"type": "frame", **payload}
        now = time.monotonic()
        if now - self._last_stats_push >= 0.5:  # counters twice a second are plenty
            self._last_stats_push = now
            message["stats"] = self.stats.snapshot()
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(message)
            except Exception:
                pass


# ---------------------------------------------------------------- service

class DemoService:
    def __init__(self):
        self._runs: Dict[str, DemoRun] = {}
        self._lock = threading.Lock()

    # -- access
    @staticmethod
    def require_demo_user(user) -> None:
        from backend.app.core.config import settings

        if not settings.DEMO_MODE:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="The demo dashboard is not enabled")
        if not scope.can_use_demo(user):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="The demo dashboard is for the demo account")

    # -- fixtures
    def ensure_fixtures(self, db: Any):
        """Create the Demo classroom and subject on first use. Returns (classroom, subject)."""
        from backend.app.modules.classrooms.repository import classroom_repository
        from backend.app.modules.subjects.repository import subject_repository

        classroom = classroom_repository.get_by_room_number(db, room_number=scope.DEMO_ROOM_NUMBER)
        if classroom is None:
            classroom = classroom_repository.create(db, classroom_data={
                "room_number": scope.DEMO_ROOM_NUMBER, "name": "Demo room (laptop camera)", "capacity": 10,
                "camera_stream_url": None, "is_active": True,
            })
        subject = subject_repository.get_by_subject_code(db, subject_code=scope.DEMO_SUBJECT_CODE)
        if subject is None:
            subject = subject_repository.create(db, subject_data={
                "subject_code": scope.DEMO_SUBJECT_CODE, "name": "Live demo", "department": "Demo",
                "description": "Laptop camera demo runs", "is_active": True,
            })
        return classroom, subject

    # -- roster
    def roster(self, db: Any) -> List[Any]:
        from backend.app.modules.students.repository import student_repository

        return [s for s in student_repository.list_students(db, skip=0, limit=5000)
                if s.is_active and scope.is_demo_student_id(s.student_id)]

    def create_student(self, db: Any, first_name: str, last_name: str):
        from backend.app.modules.students.repository import student_repository

        if len(self.roster(db)) >= MAX_DEMO_STUDENTS:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=f"The demo roster is limited to {MAX_DEMO_STUDENTS}")
        return student_repository.create(db, student_data={
            "student_id": f"{scope.DEMO_STUDENT_PREFIX}{uuid.uuid4().hex[:6].upper()}",
            "first_name": first_name, "last_name": last_name, "email": None, "is_active": True,
        })

    def demo_student(self, db: Any, student_id: str):
        from backend.app.modules.students.repository import student_repository

        student = student_repository.get_by_student_id(db, student_id=student_id) if \
            scope.is_demo_student_id(student_id) else None
        if student is None or not student.is_active:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Demo student not found")
        return student

    def remove_student(self, db: Any, student_id: str, actor) -> None:
        """Wipe the face template and take the student off the demo roster."""
        from backend.app.modules.face_registration.service import face_registration_service

        student = self.demo_student(db, student_id)
        face_registration_service.revoke(db, student.student_id, actor=actor)
        student.is_active = False
        db.commit()

    # -- runs
    def get_run(self, session_id: str) -> Optional[DemoRun]:
        return self._runs.get(session_id)

    def owned_run(self, session_id: str, user) -> DemoRun:
        run = self.get_run(session_id)
        if run is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Demo run not found")
        role = getattr(getattr(user, "role", None), "value", getattr(user, "role", None))
        if run.owner_id != user.id and role != "admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="This demo run belongs to another account")
        return run

    def active_run(self) -> Optional[DemoRun]:
        from backend.app.modules.camera.runner import FINAL_STATES, capture_manager

        for run in list(self._runs.values()):
            job = capture_manager.get(run.session_id)
            if job is not None and job.state not in FINAL_STATES:
                return run
        return None

    def start_run(self, db: Any, user, duration_seconds: int) -> Dict[str, Any]:
        """Open a real session with a signed permit in the Demo classroom, ready for the camera."""
        from backend.app.modules.sessions.models import SessionStatus
        from backend.app.modules.sessions.repository import session_repository
        from backend.app.modules.sessions.schemas import SessionCreate
        from backend.app.modules.sessions.service import session_service

        if self.active_run() is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="A demo capture is already running")
        classroom, subject = self.ensure_fixtures(db)

        # One active session per classroom: close the previous demo session first
        previous = session_repository.get_active_session_in_classroom(db, classroom_id=classroom.id)
        if previous is not None and previous.status == SessionStatus.ACTIVE.value:
            # The Demo classroom has one presenter at a time: close it whoever opened it
            session_repository.update_status(db, session=previous, new_status=SessionStatus.COMPLETED.value,
                                             end_time=datetime.now(timezone.utc))
            session_repository.revoke_permit_for_session(db, session_internal_id=previous.id)

        created = session_service.create_session(
            db, SessionCreate(classroom_id=classroom.id, subject_id=subject.id,
                              duration_minutes=DEMO_SESSION_MINUTES), user,
        )
        run = DemoRun(created.session_id, user.id, duration_seconds)
        with self._lock:
            # Keep the last few runs queryable; older ones live on as normal session records
            for old in sorted(self._runs.values(), key=lambda r: r.created_at)[:-9]:
                self._runs.pop(old.session_id, None)
            self._runs[run.session_id] = run
        return {
            "session_id": created.session_id,
            "permit_token": created.active_permit.permit_token,
            "stream_id": run.stream_id,
            "duration_seconds": duration_seconds,
            "classroom_id": classroom.id,
            "subject_id": subject.id,
            "expires_at": created.expires_at,
        }


demo_service = DemoService()
