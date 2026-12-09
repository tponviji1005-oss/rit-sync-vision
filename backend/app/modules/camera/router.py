"""
RIT Sync Vision - Capture control API

POST /api/v1/sessions/{session_id}/capture        start the AI capture window (needs the permit token)
GET  /api/v1/sessions/{session_id}/capture        live status and results summary
POST /api/v1/sessions/{session_id}/capture/stop   teacher stop
Results are stored as PRESENT_CANDIDATE / NEEDS_REVIEW records for teacher review; nothing is finalized.
"""

from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.database.session import get_db
from backend.app.modules.ai_processing.router import authorize_capture, require_capture_role
from backend.app.modules.audit_logs.service import AuditAction, audit_service
from backend.app.modules.authentication.dependencies import get_current_user
from backend.app.modules.camera import sources
from backend.app.modules.camera.runner import capture_manager
from backend.app.modules.camera.schemas import CaptureJobStatus, CaptureStartRequest
from backend.app.modules.classrooms.repository import classroom_repository
from backend.app.modules.sessions.repository import session_repository
from backend.app.modules.sessions.service import session_service
from backend.app.modules.users.models import User
from shared.schemas import SessionContext

router = APIRouter(prefix="/sessions", tags=["Capture Control"])


def _session(db, session_id: str, user: User):
    session_service.get_session(db, session_id, user)  # 404 / 403 for other teachers
    obj = session_repository.get_by_session_id(db, session_id=session_id)
    if obj is None and session_id.isdigit():
        obj = session_repository.get_by_id(db, id=int(session_id))
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Capture session not found")
    return obj


@router.post("/{session_id}/capture", response_model=CaptureJobStatus, status_code=status.HTTP_202_ACCEPTED,
             summary="Start AI Capture")
def start_capture(
    session_id: str,
    req: CaptureStartRequest,
    db=Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_capture_role()
    session_obj = _session(db, session_id, current_user)
    ctx = SessionContext(
        session_id=session_obj.session_id,
        class_id=str(session_obj.classroom_id),
        subject_id=str(session_obj.subject_id),
        teacher_id=str(session_obj.teacher_id),
        permit_id=req.permit_token,
        duration_seconds=req.duration_seconds,
    )
    authorize_capture(db, ctx, current_user)

    classroom = classroom_repository.get_by_id(db, id=session_obj.classroom_id)
    camera_value, camera_kind = sources.resolve(req.camera_source, getattr(classroom, "camera_stream_url", None))
    job = capture_manager.start(session_obj, ctx, camera_value, camera_kind, current_user.id, db)
    return job.to_status()


@router.get("/{session_id}/capture", response_model=CaptureJobStatus, summary="Capture Status")
def capture_status(session_id: str, db=Depends(get_db), current_user: User = Depends(get_current_user)):
    session_obj = _session(db, session_id, current_user)
    job = capture_manager.get(session_obj.session_id)
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No capture has been started for this session")
    return job.to_status()


@router.post("/{session_id}/capture/stop", response_model=CaptureJobStatus, summary="Stop Capture")
def stop_capture(session_id: str, db=Depends(get_db), current_user: User = Depends(get_current_user)):
    session_obj = _session(db, session_id, current_user)
    job = capture_manager.stop(session_obj.session_id)
    audit_service.record(db, AuditAction.CAPTURE_STOP_REQUESTED, "session", session_obj.session_id,
                         actor_id=current_user.id)
    return job.to_status()
