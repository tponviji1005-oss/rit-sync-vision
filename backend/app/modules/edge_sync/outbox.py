"""
RIT Sync Vision - Edge outbox writer and status.
"""

import json
import logging
import uuid
from typing import Any, Dict, Optional

from backend.app.core.config import settings
from backend.app.modules.edge_sync.models import OutboxEvent, OutboxStatus

logger = logging.getLogger(__name__)


def is_edge() -> bool:
    return settings.RUN_MODE.lower() == "edge"


def _add(db: Any, kind: str, session_code: str, payload: Dict[str, Any], event_id: Optional[str] = None) -> OutboxEvent:
    ev = OutboxEvent(
        event_id=event_id or f"{settings.DEVICE_ID}:{uuid.uuid4().hex}",
        kind=kind,
        session_code=session_code,
        payload=json.dumps(payload, default=str),
        status=OutboxStatus.PENDING,
    )
    db.add(ev)
    db.commit()
    return ev


def ensure_session_queued(db: Any, session_obj: Any) -> None:
    """Queue the session's registration once, before its first attendance event."""
    exists = db.query(OutboxEvent).filter(
        OutboxEvent.kind == "SESSION", OutboxEvent.session_code == session_obj.session_id
    ).first()
    if exists:
        return
    from backend.app.modules.classrooms.repository import classroom_repository
    from backend.app.modules.subjects.repository import subject_repository
    from backend.app.modules.users.repository import user_repository

    room = classroom_repository.get_by_id(db, id=session_obj.classroom_id)
    subject = subject_repository.get_by_id(db, id=session_obj.subject_id)
    teacher = user_repository.get_by_id(db, user_id=session_obj.teacher_id)
    _add(db, "SESSION", session_obj.session_id, {
        "session_id": session_obj.session_id,
        "room_number": getattr(room, "room_number", None),
        "subject_code": getattr(subject, "subject_code", None),
        "teacher_username": getattr(teacher, "username", None),
        "start_time": session_obj.start_time,
        "device_id": settings.DEVICE_ID,
    }, event_id=f"{settings.DEVICE_ID}:session:{session_obj.session_id}")


def record_attendance(db: Any, session_obj: Any, record: Any) -> None:
    """Queue a teacher decision (PRESENT / ABSENT) for the central server. No-op outside edge mode."""
    if not is_edge():
        return
    try:
        ensure_session_queued(db, session_obj)
        _add(db, "ATTENDANCE", session_obj.session_id, {
            "session_id": session_obj.session_id,
            "student_id": record.student_institutional_id,
            "status": record.status,
            "notes": record.notes,
            "client_timestamp": record.finalized_at or record.updated_at,
        })
    except Exception as exc:
        # The local record is already saved; surface the queueing failure loudly
        logger.error("Could not queue attendance for sync (%s)", type(exc).__name__)
        db.rollback()
        raise


def status_summary(db: Any) -> Dict[str, Any]:
    counts = {s: 0 for s in (OutboxStatus.PENDING, OutboxStatus.SYNCED, OutboxStatus.CONFLICT, OutboxStatus.REJECTED)}
    for ev in db.query(OutboxEvent.status).all():
        counts[ev[0]] = counts.get(ev[0], 0) + 1
    problems = (
        db.query(OutboxEvent)
        .filter(OutboxEvent.status.in_([OutboxStatus.CONFLICT, OutboxStatus.REJECTED]))
        .order_by(OutboxEvent.id.desc())
        .limit(20)
        .all()
    )
    retrying = (
        db.query(OutboxEvent)
        .filter(OutboxEvent.status == OutboxStatus.PENDING, OutboxEvent.attempts > 0)
        .order_by(OutboxEvent.id.desc())
        .limit(5)
        .all()
    )
    return {
        "run_mode": settings.RUN_MODE,
        "device_id": settings.DEVICE_ID,
        "server_url": settings.SYNC_SERVER_URL or None,
        "counts": counts,
        "needs_attention": [
            {"event_id": e.event_id, "kind": e.kind, "session_id": e.session_code, "status": e.status,
             "error": e.last_error} for e in problems
        ],
        "retrying": [
            {"event_id": e.event_id, "attempts": e.attempts, "next_attempt_at": e.next_attempt_at, "error": e.last_error}
            for e in retrying
        ],
    }
