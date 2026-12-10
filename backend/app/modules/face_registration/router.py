"""
RIT Sync Vision - Face Registration API

POST   /api/v1/students/{student_id}/face   enroll from 1-5 images (multipart field "images")
GET    /api/v1/students/{student_id}/face   enrollment status
DELETE /api/v1/students/{student_id}/face   revoke (consent withdrawal, admin)
Only authorized, consented images may be uploaded. Images are never stored.
"""

from typing import List

from fastapi import APIRouter, Depends, File, UploadFile

from backend.app.database.session import get_db
from backend.app.modules.authentication.dependencies import get_current_user, require_admin
from backend.app.modules.face_registration.schemas import FaceEnrollmentResponse, FaceRegistrationStatus
from backend.app.modules.face_registration.service import MAX_IMAGE_BYTES, face_registration_service
from backend.app.modules.users.models import User

router = APIRouter(prefix="/students", tags=["Face Registration"])


@router.get("/{student_id}/face", response_model=FaceRegistrationStatus, summary="Face Enrollment Status")
def get_face_status(student_id: str, db=Depends(get_db), current_user: User = Depends(get_current_user)):
    return face_registration_service.status_for(db, student_id)


@router.post("/{student_id}/face", response_model=FaceEnrollmentResponse, summary="Enroll Student Face")
async def enroll_face(
    student_id: str,
    images: List[UploadFile] = File(..., description="1-5 photos, each with exactly one face"),
    db=Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    blobs = [await f.read(MAX_IMAGE_BYTES + 1) for f in images]
    return face_registration_service.enroll(db, student_id, blobs, actor=current_user)


@router.delete("/{student_id}/face", response_model=FaceRegistrationStatus, summary="Revoke Face Template (Admin)")
def revoke_face(student_id: str, db=Depends(get_db), admin: User = Depends(require_admin)):
    return face_registration_service.revoke(db, student_id, actor=admin)
