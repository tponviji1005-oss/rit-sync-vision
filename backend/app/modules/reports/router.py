"""
RIT Sync Vision - Reports API
"""

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from backend.app.database.session import get_db
from backend.app.modules.authentication.dependencies import get_current_user
from backend.app.modules.reports.service import report_service
from backend.app.modules.users.models import User

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("/sessions/{session_id}/csv", summary="Session Attendance CSV")
def session_csv(session_id: str, db=Depends(get_db), current_user: User = Depends(get_current_user)):
    body = report_service.session_csv(db, session_id, current_user)
    return Response(
        content=body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="attendance-{session_id}.csv"'},
    )


@router.get("/students/{student_id}", summary="Student Attendance Summary")
def student_summary(student_id: str, db=Depends(get_db), current_user: User = Depends(get_current_user)):
    return report_service.student_summary(db, student_id, current_user)
