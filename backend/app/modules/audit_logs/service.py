"""
RIT Sync Vision - Audit Log Service
"""

import json
import logging
from typing import Any, Dict, List, Optional

from backend.app.modules.audit_logs.models import AuditLog
from backend.app.modules.audit_logs.schemas import AuditLogResponse

logger = logging.getLogger(__name__)

# Keys that must never reach the audit log, whatever a caller passes in
_FORBIDDEN_KEYS = {"embedding", "image", "frame", "permit_token", "token", "password", "template"}


class AuditAction:
    ATTENDANCE_FINALIZED = "ATTENDANCE_FINALIZED"
    ATTENDANCE_CORRECTED = "ATTENDANCE_CORRECTED"
    ATTENDANCE_MANUAL_ENTRY = "ATTENDANCE_MANUAL_ENTRY"
    FACE_ENROLLED = "FACE_ENROLLED"
    FACE_REVOKED = "FACE_REVOKED"
    CAPTURE_STARTED = "CAPTURE_STARTED"
    CAPTURE_STOP_REQUESTED = "CAPTURE_STOP_REQUESTED"
    CAPTURE_FINISHED = "CAPTURE_FINISHED"


class AuditLogService:
    def record(
        self,
        db: Any,
        action: str,
        entity_type: str,
        entity_id: Optional[Any] = None,
        actor_id: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> Optional[AuditLog]:
        """Append one audit entry. Failures are logged and never break the calling action."""
        clean = {k: v for k, v in (details or {}).items() if k.lower() not in _FORBIDDEN_KEYS}
        try:
            entry = AuditLog(
                actor_id=actor_id,
                action=action,
                entity_type=entity_type,
                entity_id=None if entity_id is None else str(entity_id),
                details=json.dumps(clean, default=str),
            )
            db.add(entry)
            db.commit()
            db.refresh(entry)
            return entry
        except Exception as exc:
            logger.error("Audit log write failed (%s)", type(exc).__name__)
            try:
                db.rollback()
            except Exception:
                pass
            return None

    def list(
        self,
        db: Any,
        action: Optional[str] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[AuditLogResponse]:
        q = db.query(AuditLog)
        if action:
            q = q.filter(AuditLog.action == action)
        if entity_type:
            q = q.filter(AuditLog.entity_type == entity_type)
        if entity_id:
            q = q.filter(AuditLog.entity_id == entity_id)
        rows = q.order_by(AuditLog.id.desc()).offset(skip).limit(min(limit, 500)).all()
        return [
            AuditLogResponse(
                id=r.id,
                actor_id=r.actor_id,
                action=r.action,
                entity_type=r.entity_type,
                entity_id=r.entity_id,
                details=json.loads(r.details) if r.details else {},
                created_at=r.created_at,
            )
            for r in rows
        ]


audit_service = AuditLogService()
