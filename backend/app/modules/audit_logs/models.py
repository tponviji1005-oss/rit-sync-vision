"""
RIT Sync Vision - Audit Log Model

Append-only record of who did what: teacher corrections and finalization, face enrollment
and revocation, capture start/stop. Never stores images, embeddings or tokens.
"""

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text

from backend.app.database.base import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    action = Column(String(64), nullable=False, index=True)
    entity_type = Column(String(64), nullable=False, index=True)
    entity_id = Column(String(64), nullable=True, index=True)
    details = Column(Text, nullable=True)  # JSON, no personal biometric data
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
