"""
RIT Sync Vision - Capture Job Schemas
"""

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class CaptureStartRequest(BaseModel):
    permit_token: str = Field(..., min_length=1, description="permit_token from POST /api/v1/sessions/")
    camera_source: Optional[str] = Field(
        None,
        description="'synthetic', a device index such as '0', an rtsp:// or http(s):// URL, csi://0?platform=pi, "
        "sim://?... (fault simulator), or a clip in RECORDINGS_DIR. Default: the classroom camera, then "
        "CAMERA_RTSP_STREAM_URL, then CAMERA_URI.",
    )
    duration_seconds: int = Field(30, ge=30, le=120, description="Capture window (30-120 s)")


class CaptureJobStatus(BaseModel):
    session_id: str
    state: str  # QUEUED | INITIALIZING | CAPTURING | PROCESSING | COMPLETED | STOPPED | FAILED
    camera_kind: str
    duration_seconds: int
    started_at: datetime
    finished_at: Optional[datetime] = None
    stop_requested: bool = False
    frames_processed: Optional[int] = None
    tracks_detected: Optional[int] = None
    processing_time_ms: Optional[float] = None
    model_version: Optional[str] = None
    fault_reasons: List[str] = []
    stored: Dict[str, int] = {}
    error: Optional[str] = None
