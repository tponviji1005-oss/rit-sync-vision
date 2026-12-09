"""
RIT Sync Vision - Offline Synchronization Router
"""

from typing import Any, List
from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.database.session import get_db
from backend.app.modules.authentication.dependencies import get_current_user
from backend.app.modules.sessions.repository import session_repository
from backend.app.modules.synchronization.models import SyncEvent
from backend.app.modules.synchronization.repository import sync_repository
from backend.app.modules.synchronization.schemas import (
    EdgeSessionRegistration,
    SyncBatchRequest,
    SyncBatchResponse,
    SyncEventResponse,
)
from backend.app.modules.synchronization.service import sync_service
from backend.app.modules.users.models import User, UserRole

router = APIRouter(prefix="/sync", tags=["Offline Synchronization"])


@router.get("/status")
def get_sync_status():
    """Health and status endpoint for offline synchronization module."""
    return {"status": "ready", "module": "synchronization", "version": "1.0.0"}


@router.post("/attendance", response_model=SyncBatchResponse, status_code=status.HTTP_200_OK)
def sync_offline_attendance(
    batch: SyncBatchRequest,
    current_user: User = Depends(get_current_user),
    db: Any = Depends(get_db),
):
    """
    Synchronize a batch of offline attendance operations idempotently.

    - Requires authenticated Teacher or Administrator.
    - Idempotent: repeated submission with identical event_id returns DUPLICATE safely.
    - Replay protection: differing payloads for the same event_id surface as CONFLICT.
    - Conflict surfacing: teacher-finalized attendance records are never silently overwritten.
    - Partial batch resilience: invalid events receive REJECTED without failing valid events.
    """
    return sync_service.process_sync_batch(db, batch, current_user)


@router.get("/events/{event_id}", response_model=SyncEventResponse)
def get_sync_event(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: Any = Depends(get_db),
):
    """Retrieve details and audit information for a specific synchronization event."""
    event = sync_repository.get_by_event_id(db, event_id)
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sync event '{event_id}' not found",
        )

    # Teacher access isolation: teacher can only inspect events for sessions they own
    role_str = current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role)
    if role_str == "teacher":
        session = session_repository.get_by_id(db, event.session_id)
        if session and session.teacher_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to inspect sync events for this session",
            )

    return event


@router.get("/sessions/{session_id}/events", response_model=List[SyncEventResponse])
def list_session_sync_events(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Any = Depends(get_db),
):
    """List all synchronization events recorded for a capture session."""
    session = session_repository.get_by_session_id(db, session_id)
    if not session and session_id.isdigit():
        session = session_repository.get_by_id(db, int(session_id))

    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found",
        )

    role_str = current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role)
    if role_str == "teacher" and session.teacher_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access sync events for this session",
        )

    return sync_repository.list_by_session(db, session.id)


@router.post("/sessions", summary="Register an Edge Session (idempotent)")
def register_edge_session(
    reg: EdgeSessionRegistration,
    db=Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Called by an edge device's sync client before it pushes attendance for a session.
    Creates the session here as COMPLETED (the edge device owns the live session), or returns
    the existing one. 200 = already registered, 201 = created, 409 = same code, different data.
    """
    from datetime import datetime, timezone

    from fastapi.responses import JSONResponse

    from backend.app.modules.classrooms.repository import classroom_repository
    from backend.app.modules.sessions.repository import session_repository
    from backend.app.modules.subjects.repository import subject_repository
    from backend.app.modules.users.models import UserRole
    from backend.app.modules.users.repository import user_repository

    room = classroom_repository.get_by_room_number(db, reg.room_number)
    subject = subject_repository.get_by_subject_code(db, reg.subject_code)
    if not room or not subject:
        raise HTTPException(status_code=422, detail="Classroom or subject is not known on the server")

    teacher = user_repository.get_by_username(db, reg.teacher_username) if reg.teacher_username else None
    is_admin = current_user.role in (UserRole.ADMIN, UserRole.ADMIN.value)
    if teacher is None or (not is_admin and teacher.id != current_user.id):
        teacher = current_user

    existing = session_repository.get_by_session_id(db, reg.session_id)
    if existing:
        if existing.classroom_id != room.id or existing.subject_id != subject.id:
            raise HTTPException(status_code=409, detail="Session code already used for a different class")
        return JSONResponse(status_code=200, content={"session_id": existing.session_id, "created": False})

    start = reg.start_time or datetime.now(timezone.utc)
    created = session_repository.create_session(db, {
        "session_id": reg.session_id,
        "classroom_id": room.id,
        "subject_id": subject.id,
        "teacher_id": teacher.id,
        "status": "COMPLETED",
        "start_time": start,
        "expires_at": start,
    })
    return JSONResponse(status_code=201, content={"session_id": created.session_id, "created": True})
