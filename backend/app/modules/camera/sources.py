"""
RIT Sync Vision - Camera source resolution and allow-listing.

A client may only choose sources that cannot be abused to read arbitrary server files:
'synthetic', a device index, a network stream URL, or a video under storage/videos/.
"""

from pathlib import Path
from typing import Optional, Tuple, Union

from fastapi import HTTPException, status

from backend.app.core.config import settings

VIDEO_DIR_NAME = "videos"


def videos_dir() -> Path:
    return (Path(settings.STORAGE_DIR) / VIDEO_DIR_NAME).resolve()


def classify(source: str) -> Tuple[Union[int, str], str]:
    """Return (value for the camera adapter, kind). Raise 400 for anything not allowed."""
    s = (source or "").strip()
    if s.lower() == "synthetic":
        return "synthetic", "synthetic"
    if s.isdigit():
        return int(s), "device"
    if s.lower().startswith(("rtsp://", "rtsps://", "http://", "https://")):
        return s, "stream"
    candidate = Path(s)
    if not candidate.is_absolute():
        candidate = videos_dir() / candidate
    candidate = candidate.resolve()
    if videos_dir() in candidate.parents and candidate.is_file():
        return str(candidate), "file"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="camera_source must be 'synthetic', a device index, a stream URL, or a video in storage/videos/",
    )


def resolve(requested: Optional[str], classroom_stream_url: Optional[str]) -> Tuple[Union[int, str], str]:
    if requested:
        return classify(requested)
    if classroom_stream_url:
        return classify(classroom_stream_url)
    if settings.CAMERA_RTSP_STREAM_URL:
        return classify(settings.CAMERA_RTSP_STREAM_URL)
    return 0, "device"
