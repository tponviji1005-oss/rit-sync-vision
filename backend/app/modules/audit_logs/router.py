"""
RIT Sync Vision - Audit Log API Router (Admin only)
"""

from typing import List, Optional

from fastapi import APIRouter, Depends

from backend.app.database.session import get_db
from backend.app.modules.audit_logs.schemas import AuditLogResponse
from backend.app.modules.audit_logs.service import audit_service
from backend.app.modules.authentication.dependencies import require_admin
from backend.app.modules.users.models import User

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get("/", response_model=List[AuditLogResponse], summary="List Audit Log Entries (Admin)")
def list_audit_logs(
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
    db=Depends(get_db),
    admin: User = Depends(require_admin),
):
    return audit_service.list(
        db, action=action, entity_type=entity_type, entity_id=entity_id, skip=skip, limit=limit
    )
