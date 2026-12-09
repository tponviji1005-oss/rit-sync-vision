"""
RIT Sync Vision - Edge outbox.

On an edge device every teacher decision is written to this outbox in the same database as the
attendance record, before it counts as "queued". The sync client delivers it to the central
server later; an event leaves PENDING only after the server acknowledged it (MANAGE.md §7).
"""

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Integer, String, Text

from backend.app.database.base import Base


class OutboxStatus:
    PENDING = "PENDING"      # waiting for (re)delivery
    SYNCED = "SYNCED"        # acknowledged by the server (SYNCED or DUPLICATE)
    CONFLICT = "CONFLICT"    # server kept a different teacher-finalized value: needs a person
    REJECTED = "REJECTED"    # server refused it (unknown student, etc.): needs a person


class OutboxEvent(Base):
    __tablename__ = "edge_outbox"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(100), unique=True, index=True, nullable=False)
    kind = Column(String(20), nullable=False)  # SESSION | ATTENDANCE
    session_code = Column(String(50), nullable=False, index=True)
    payload = Column(Text, nullable=False)  # JSON; never images, embeddings or tokens
    status = Column(String(20), nullable=False, default=OutboxStatus.PENDING, index=True)
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    synced_at = Column(DateTime, nullable=True)
