"""
RIT Sync Vision - Face Registration Service

image upload -> ai_engine FaceEnroller (exactly one usable face) -> template
-> AES-GCM encryption -> face_templates row. Images are decoded in memory and discarded.
"""

import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any, List, Optional

import cv2
import numpy as np
from fastapi import HTTPException, status

from backend.app.modules.audit_logs.service import AuditAction, audit_service
from backend.app.modules.face_registration.models import FaceTemplate
from backend.app.modules.face_registration.schemas import FaceEnrollmentResponse, FaceRegistrationStatus
from backend.app.modules.students.models import Student
from backend.app.modules.students.repository import student_repository
from backend.app.modules.users.models import User
from shared.schemas import EnrolledTemplate

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGES = 5


class FaceRegistrationService:
    def __init__(self):
        self._enroller = None
        self._protector = None
        self._lock = threading.Lock()

    # Lazily created so importing the backend never loads models or keys
    @property
    def enroller(self):
        with self._lock:
            if self._enroller is None:
                from ai_engine.enrollment import FaceEnroller

                self._enroller = FaceEnroller()
            return self._enroller

    @property
    def protector(self):
        with self._lock:
            if self._protector is None:
                import hashlib

                from ai_engine.privacy.template_protection import TemplateProtectionManager
                from backend.app.core.config import settings

                # The key comes from backend settings (.env), so it is honoured even when it is
                # not exported to the process environment. Same derivation as ai_engine (SHA-256).
                key = settings.TEMPLATE_ENCRYPTION_KEY
                self._protector = TemplateProtectionManager(
                    master_key=hashlib.sha256(key.encode()).digest() if key else None
                )
            return self._protector

    def _get_student(self, db: Any, student_id: str) -> Student:
        student = student_repository.get_by_student_id(db, student_id=student_id)
        if not student:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
        return student

    def _active_template(self, db: Any, student: Student) -> Optional[FaceTemplate]:
        return (
            db.query(FaceTemplate)
            .filter(FaceTemplate.student_id == student.id, FaceTemplate.is_active.is_(True))
            .order_by(FaceTemplate.id.desc())
            .first()
        )

    @staticmethod
    def decode_image(data: bytes) -> np.ndarray:
        if not data:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty image upload")
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Image larger than 5 MB")
        img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File is not a readable image")
        return img

    def status_for(self, db: Any, student_id: str) -> FaceRegistrationStatus:
        student = self._get_student(db, student_id)
        tpl = self._active_template(db, student)
        return FaceRegistrationStatus(
            student_id=student.student_id,
            is_enrolled=tpl is not None,
            model_version=tpl.model_version if tpl else None,
            images_used=tpl.images_used if tpl else None,
            enrolled_at=tpl.created_at if tpl else None,
        )

    def enroll(self, db: Any, student_id: str, images: List[bytes], actor: User) -> FaceEnrollmentResponse:
        student = self._get_student(db, student_id)
        if not student.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Student is inactive")
        if not images or len(images) > MAX_IMAGES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=f"Upload between 1 and {MAX_IMAGES} images"
            )

        frames = [self.decode_image(b) for b in images]
        full_name = f"{student.first_name} {student.last_name}".strip()
        result = self.enroller.enroll_images(student.student_id, full_name, frames)
        for f in frames:  # privacy: drop pixel data immediately
            f.fill(0)
        del frames

        reasons = [getattr(r, "value", str(r)) for r in result.reason_codes]
        if not result.success or result.template is None:
            raise HTTPException(
                status_code=422,
                detail={"message": result.message, "rejected_reasons": reasons},
            )

        encrypted = self.protector.encrypt_template(result.template)
        now = datetime.now(timezone.utc)
        # A new enrollment replaces the previous template
        for old in db.query(FaceTemplate).filter(
            FaceTemplate.student_id == student.id, FaceTemplate.is_active.is_(True)
        ):
            old.is_active = False
            old.revoked_at = now
        tpl = FaceTemplate(
            student_id=student.id,
            model_version=result.template.model_version,
            encrypted_record=json.dumps(encrypted),
            images_used=result.images_used,
            created_by_id=actor.id,
        )
        db.add(tpl)
        student.is_enrolled = True
        db.commit()
        db.refresh(tpl)

        audit_service.record(
            db,
            AuditAction.FACE_ENROLLED,
            "student",
            student.student_id,
            actor_id=actor.id,
            details={"model_version": tpl.model_version, "images_submitted": len(images)},
        )
        return FaceEnrollmentResponse(
            student_id=student.student_id,
            is_enrolled=True,
            model_version=tpl.model_version,
            images_used=tpl.images_used,
            enrolled_at=tpl.created_at,
            message=result.message,
            rejected_reasons=reasons,
        )

    def revoke(self, db: Any, student_id: str, actor: User) -> FaceRegistrationStatus:
        """Consent withdrawal: deactivate and wipe the ciphertext."""
        student = self._get_student(db, student_id)
        now = datetime.now(timezone.utc)
        count = 0
        for tpl in db.query(FaceTemplate).filter(FaceTemplate.student_id == student.id):
            if tpl.is_active:
                count += 1
            tpl.is_active = False
            tpl.revoked_at = tpl.revoked_at or now
            tpl.encrypted_record = "{}"
        student.is_enrolled = False
        db.commit()
        audit_service.record(
            db, AuditAction.FACE_REVOKED, "student", student.student_id, actor_id=actor.id,
            details={"templates_revoked": count},
        )
        return FaceRegistrationStatus(student_id=student.student_id, is_enrolled=False)

    def load_active_templates(self, db: Any) -> List[EnrolledTemplate]:
        """Decrypt every active template of an active student, for an AI capture run."""
        rows = (
            db.query(FaceTemplate, Student)
            .join(Student, Student.id == FaceTemplate.student_id)
            .filter(FaceTemplate.is_active.is_(True), Student.is_active.is_(True))
            .all()
        )
        templates: List[EnrolledTemplate] = []
        for tpl, _student in rows:
            try:
                templates.append(self.protector.decrypt_template(json.loads(tpl.encrypted_record)))
            except Exception as exc:
                logger.error("Skipping unreadable face template id=%s (%s)", tpl.id, type(exc).__name__)
        return templates


face_registration_service = FaceRegistrationService()
