"""
RIT Sync Vision - Encrypted Face Template Storage

One active template per student. The template (embedding) is stored only as AES-GCM
ciphertext produced by ai_engine's TemplateProtectionManager. Enrollment images are never stored.
"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text

from backend.app.database.base import Base


class FaceTemplate(Base):
    __tablename__ = "face_templates"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False, index=True)
    model_version = Column(String(128), nullable=False)
    encrypted_record = Column(Text, nullable=False)  # JSON: nonce, ciphertext, checksum
    images_used = Column(Integer, nullable=False, default=1)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    revoked_at = Column(DateTime, nullable=True)
