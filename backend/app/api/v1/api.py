"""
RIT Sync Vision - API v1 Router
"""

from fastapi import APIRouter
from backend.app.modules.attendance.router import router as attendance_router
from backend.app.modules.authentication.router import router as auth_router
from backend.app.modules.classrooms.router import router as classrooms_router
from backend.app.modules.sessions.router import router as sessions_router
from backend.app.modules.students.router import router as students_router
from backend.app.modules.subjects.router import router as subjects_router
from backend.app.modules.synchronization.router import router as sync_router
from backend.app.modules.users.router import router as users_router
from backend.app.modules.audit_logs.router import router as audit_router
from backend.app.modules.camera.router import router as capture_router
from backend.app.modules.edge_sync.router import router as edge_router
from backend.app.modules.face_registration.router import router as face_router
from backend.app.modules.reports.router import router as reports_router
from backend.app.modules.demo.router import router as demo_router

api_router = APIRouter()

# Mount authentication, user, student, classroom, subject, session, attendance, and sync routers
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(students_router)
api_router.include_router(classrooms_router)
api_router.include_router(subjects_router)
api_router.include_router(sessions_router)
api_router.include_router(attendance_router)
api_router.include_router(sync_router)
api_router.include_router(face_router)
api_router.include_router(capture_router)
api_router.include_router(reports_router)
api_router.include_router(audit_router)
api_router.include_router(edge_router)
api_router.include_router(demo_router)


@api_router.get("/health", tags=["Health"])
async def versioned_health_check():
    """
    Versioned health check endpoint for RIT-Sync Vision API v1.
    """
    from backend.app.core.config import settings

    return {
        "status": "ok",
        "service": "rit-sync-vision-backend",
        "version": "v1",
        "run_mode": settings.RUN_MODE,
    }
