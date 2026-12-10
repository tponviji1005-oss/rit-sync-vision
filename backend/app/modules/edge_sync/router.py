"""
RIT Sync Vision - Edge sync status and control.
"""

from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.core.config import settings
from backend.app.database.session import get_db
from backend.app.modules.authentication.dependencies import get_current_user, require_admin
from backend.app.modules.edge_sync.client import sync_worker
from backend.app.modules.edge_sync.outbox import status_summary
from backend.app.modules.users.models import User

router = APIRouter(prefix="/edge", tags=["Edge Sync"])


@router.get("/sync-status", summary="Edge Outbox Status")
def sync_status(db=Depends(get_db), current_user: User = Depends(get_current_user)):
    summary = status_summary(db)
    client = sync_worker.client
    summary["last_success"] = client.last_success if client else None
    summary["last_error"] = client.last_error if client else None
    return summary


@router.post("/sync-now", summary="Deliver Queued Decisions Now (Admin)")
def sync_now(admin: User = Depends(require_admin)):
    if settings.RUN_MODE.lower() != "edge":
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Only an edge device has an outbox to deliver")
    return sync_worker.run_now()
