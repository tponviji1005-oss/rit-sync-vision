"""
RIT Sync Vision - Face Registration Schemas (metadata only, never biometric data)
"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class FaceRegistrationStatus(BaseModel):
    student_id: str
    is_enrolled: bool
    model_version: Optional[str] = None
    images_used: Optional[int] = None
    enrolled_at: Optional[datetime] = None


class FaceEnrollmentResponse(FaceRegistrationStatus):
    message: str
    rejected_reasons: List[str] = []
