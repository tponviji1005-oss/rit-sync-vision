"""
RIT Sync Vision - Reports

Built only from stored attendance data. NOT_OBSERVED is reported as its own state and
never counted as absent; only teacher-finalized records count as PRESENT or ABSENT.
"""

import csv
import io
from typing import Any, Dict

from backend.app.modules.attendance.models import AttendanceStatus
from backend.app.modules.attendance.service import attendance_service
from backend.app.modules.students.repository import student_repository
from backend.app.modules.users.models import User

CSV_COLUMNS = ["student_id", "name", "status", "finalized", "confidence", "source", "notes"]


class ReportService:
    def session_csv(self, db: Any, session_id: str, user: User) -> str:
        summary = attendance_service.get_session_attendance(db, session_identifier=session_id, current_user=user)
        names = {
            s.student_id: f"{s.first_name} {s.last_name}".strip()
            for s in student_repository.list_students(db, skip=0, limit=5000)
        }
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(CSV_COLUMNS)
        for r in summary.records:
            writer.writerow([
                r.student_institutional_id,
                names.get(r.student_institutional_id, ""),
                r.status,
                "yes" if r.is_finalized else "no",
                "" if r.confidence is None else f"{r.confidence:.2f}",
                r.source or "",
                (r.notes or "").replace("\n", " "),
            ])
        return buf.getvalue()

    def student_summary(self, db: Any, student_id: str, user: User) -> Dict[str, Any]:
        records = attendance_service.get_student_history(db, student_identifier=student_id, current_user=user)
        present = sum(1 for r in records if r.is_finalized and r.status == AttendanceStatus.PRESENT.value)
        absent = sum(1 for r in records if r.is_finalized and r.status == AttendanceStatus.ABSENT.value)
        pending = sum(1 for r in records if not r.is_finalized)
        decided = present + absent
        return {
            "student_id": student_id,
            "sessions_recorded": len(records),
            "finalized_present": present,
            "finalized_absent": absent,
            "awaiting_teacher_review": pending,
            "attendance_rate": round(present / decided, 4) if decided else None,
            "note": "Rate uses teacher-finalized records only; unreviewed and NOT_OBSERVED records are excluded.",
        }


report_service = ReportService()
