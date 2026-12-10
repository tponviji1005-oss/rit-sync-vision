"""
RIT Sync Vision - Background capture runner.

Runs one AI capture window per session in a worker thread:
permit check -> camera -> ai_engine pipeline -> candidates stored -> audit entry.
State is kept in memory (one process, one camera); finished jobs stay queryable until restart.
"""

import logging
import threading
from datetime import datetime, timezone
from typing import Dict, Optional

from fastapi import HTTPException, status

from backend.app.modules.audit_logs.service import AuditAction, audit_service
from backend.app.modules.camera.schemas import CaptureJobStatus

logger = logging.getLogger(__name__)

FINAL_STATES = {"COMPLETED", "STOPPED", "FAILED"}


class CaptureJob:
    def __init__(self, session_code: str, camera_kind: str, duration: int, adapter, on_frame=None):
        self.session_code = session_code
        self.camera_kind = camera_kind
        self.duration = duration
        self.adapter = adapter
        self.state = "QUEUED"
        self.started_at = datetime.now(timezone.utc)
        self.finished_at: Optional[datetime] = None
        self.stop_requested = False
        self.result = None
        self.stored: Dict[str, int] = {}
        self.error: Optional[str] = None
        self.done = threading.Event()
        self.on_frame = on_frame  # optional live view (demo dashboard); None for teacher captures

    def on_progress(self, payload: dict) -> None:
        state = payload.get("state")
        if state:
            self.state = state

    def to_status(self) -> CaptureJobStatus:
        r = self.result
        return CaptureJobStatus(
            session_id=self.session_code,
            state=self.state,
            camera_kind=self.camera_kind,
            duration_seconds=self.duration,
            started_at=self.started_at,
            finished_at=self.finished_at,
            stop_requested=self.stop_requested,
            frames_processed=getattr(r, "total_frames_processed", None),
            tracks_detected=getattr(r, "total_tracks_detected", None),
            processing_time_ms=getattr(r, "processing_time_ms", None),
            model_version=getattr(r, "model_version", None),
            fault_reasons=[getattr(f, "value", str(f)) for f in (getattr(r, "fault_reasons", None) or [])],
            stored=self.stored,
            error=self.error,
        )


class CaptureJobManager:
    def __init__(self):
        self._jobs: Dict[str, CaptureJob] = {}
        self._registry_lock = threading.Lock()

    def get(self, session_code: str) -> Optional[CaptureJob]:
        return self._jobs.get(session_code)

    def start(self, session_obj, ctx, camera_value, camera_kind: str, actor_id: int, db, on_frame=None) -> CaptureJob:
        from ai_engine.camera_input import CameraInputAdapter
        from ai_engine.hardware import open_indicator
        from backend.app.core.config import settings
        from backend.app.modules.ai_processing.service import ai_service

        with self._registry_lock:
            current = self._jobs.get(session_obj.session_id)
            if current and current.state not in FINAL_STATES:
                raise HTTPException(status.HTTP_409_CONFLICT, detail="A capture is already running for this session")
            if not ai_service.capture_lock.acquire(blocking=False):
                raise HTTPException(status.HTTP_409_CONFLICT, detail="Another capture is already running on this device")
            try:
                adapter = CameraInputAdapter(source=camera_value, indicator=open_indicator(settings.CAPTURE_INDICATOR))
            except Exception as exc:
                ai_service.capture_lock.release()
                raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"Camera source not usable ({type(exc).__name__})")
            job = CaptureJob(session_obj.session_id, camera_kind, ctx.duration_seconds, adapter, on_frame=on_frame)
            self._jobs[session_obj.session_id] = job

        audit_service.record(
            db, AuditAction.CAPTURE_STARTED, "session", session_obj.session_id, actor_id=actor_id,
            details={"camera_kind": camera_kind, "duration_seconds": ctx.duration_seconds},
        )
        thread = threading.Thread(
            target=self._run, args=(job, session_obj.id, ctx, actor_id), name=f"capture-{job.session_code}", daemon=True
        )
        thread.start()
        return job

    def stop(self, session_code: str) -> CaptureJob:
        job = self._jobs.get(session_code)
        if not job:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No capture has been started for this session")
        if job.state not in FINAL_STATES:
            job.stop_requested = True
            job.adapter.request_stop()
        return job

    def _run(self, job: CaptureJob, session_pk: int, ctx, actor_id: int) -> None:
        from backend.app.database.session import SessionLocal
        from backend.app.modules.ai_processing.service import ai_service
        from backend.app.modules.attendance.ai_integration import ai_observation_service
        from backend.app.modules.face_registration.service import face_registration_service
        from backend.app.modules.sessions.repository import session_repository
        from backend.app.modules.students.repository import student_repository

        db = SessionLocal()
        try:
            from backend.app.modules.demo import scope

            # Demo sessions use only Demo students; real sessions never see them
            session_row = session_repository.get_by_id(db, id=session_pk)
            templates = scope.templates_for_session(db, session_row, face_registration_service.load_active_templates(db))
            students = [s for s in scope.students_for_session(
                db, session_row, student_repository.list_students(db, skip=0, limit=5000)) if s.is_active]
            roster_ids = [s.student_id for s in students]
            roster_names = {s.student_id: f"{s.first_name} {s.last_name}".strip() for s in students}

            job.result = ai_service.pipeline.process_session(
                session_context=ctx,
                camera_adapter=job.adapter,
                enrolled_templates=templates,
                roster_student_ids=roster_ids,
                roster_names=roster_names,
                on_progress=job.on_progress,
                on_frame=job.on_frame,
            )
            job.state = getattr(job.result.status, "value", str(job.result.status))

            session_obj = session_repository.get_by_id(db, id=session_pk)
            if session_obj is not None and session_obj.status == "ACTIVE":
                job.stored = ai_observation_service.ingest_ai_result(db, session_obj, job.result)
            else:
                job.error = "Session was no longer active; candidates were not stored"
        except Exception as exc:
            logger.error("Capture job %s failed (%s)", job.session_code, type(exc).__name__)
            job.state = "FAILED"
            job.error = f"Capture failed ({type(exc).__name__})"
            try:
                db.rollback()
            except Exception:
                pass
        finally:
            ai_service.capture_lock.release()
            job.finished_at = datetime.now(timezone.utc)
            audit_service.record(
                db, AuditAction.CAPTURE_FINISHED, "session", job.session_code, actor_id=actor_id,
                details={"state": job.state, **job.stored},
            )
            db.close()
            job.done.set()


capture_manager = CaptureJobManager()
