"""
RIT-Sync Vision - AI Processing API Router
Provides endpoints for AI health checks and session execution.

Security:
- Every endpoint requires an authenticated teacher or admin.
- /process-session opens a camera, so it also requires a valid capture permit: the
  `session_context.permit_id` must be the signed permit token issued by
  POST /api/v1/sessions/, still active, for the same session, and owned by the caller
  (admins may run any session). Without that the camera is never opened.
"""

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from backend.app.database.session import get_db
from backend.app.modules.ai_processing.service import ai_service
from backend.app.modules.authentication.dependencies import get_current_user
from backend.app.modules.sessions.service import session_service
from backend.app.modules.users.models import User
from shared.schemas import (
    AIProcessingResult,
    DeviceHealthStatus,
    EnrolledTemplate,
    SessionContext,
)

router = APIRouter(prefix="/api/v1/ai", tags=["AI Engine"])


class ProcessSessionRequest(BaseModel):
    session_context: SessionContext
    camera_source: str = "synthetic"  # "0" for default webcam, file path, or "synthetic"
    enrolled_templates: List[EnrolledTemplate] = []
    roster_student_ids: List[str] = []
    roster_names: Optional[Dict[str, str]] = None


def _parse_source(camera_source: str):
    return int(camera_source) if camera_source.isdigit() else camera_source


def require_capture_role() -> None:
    """A central server (RUN_MODE=server) has no cameras: captures run on edge devices."""
    from backend.app.core.config import settings

    if settings.RUN_MODE.lower() == "server":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This is the central server: captures run on the classroom edge devices",
        )


def authorize_capture(db, ctx: SessionContext, current_user: User) -> None:
    """
    Raise 403 unless ctx.permit_id is a valid, active permit for ctx.session_id that the
    current user may use. Called before any camera is opened.
    """
    result = session_service.validate_permit(db, ctx.permit_id)
    if not result.valid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Capture refused: {result.message}")
    if result.session_id != ctx.session_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Capture refused: permit was issued for a different session",
        )
    # Raises 403/404 when a teacher tries to use another teacher's session
    session_service.get_session(db, ctx.session_id, current_user)


@router.get("/health", response_model=DeviceHealthStatus)
def get_ai_health(
    camera_source: str = "synthetic",
    current_user: User = Depends(get_current_user),
):
    """
    Validates readiness of camera, AI detection models, and feature extractors.
    Runs in threadpool.
    """
    try:
        return ai_service.get_health(camera_source=_parse_source(camera_source))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Health check failed: {type(e).__name__}")


@router.get("/hardware")
def get_hardware(current_user: User = Depends(get_current_user)):
    """
    Hardware Abstraction Layer view: the configured capture device and its health, the capture
    indicator, and every available driver. Credentials in stream URLs are redacted.
    """
    from ai_engine.hardware import available_drivers, open_device
    from ai_engine.hardware.drivers.opencv_capture import redact
    from backend.app.core.config import settings

    configured = settings.CAMERA_URI or "0"
    try:
        device = open_device(configured)
        healthy, details = device.health()
        info = device.info()
        device_view = {"driver": info.driver, "uri": info.uri, "live": info.live, "healthy": healthy, **details}
    except Exception as e:
        device_view = {"uri": redact(configured), "healthy": False, "status": "error", "error": type(e).__name__}
    return {
        "configured_source": redact(configured),
        "indicator": settings.CAPTURE_INDICATOR,
        "device": device_view,
        "drivers": available_drivers(),
    }


@router.post("/process-session", response_model=AIProcessingResult)
def process_capture_session(
    req: ProcessSessionRequest,
    db=Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Executes a bounded capture session and returns structured attendance proposals.
    Runs in threadpool.
    Non-negotiable rule: NOT_OBSERVED != ABSENT.
    """
    require_capture_role()
    authorize_capture(db, req.session_context, current_user)
    if not ai_service.capture_lock.acquire(blocking=False):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Another capture is already running")
    try:
        return ai_service.execute_session(
            session_context=req.session_context,
            camera_source=_parse_source(req.camera_source),
            enrolled_templates=req.enrolled_templates,
            roster_student_ids=req.roster_student_ids,
            roster_names=req.roster_names,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI session execution error: {type(e).__name__}")
    finally:
        ai_service.capture_lock.release()
