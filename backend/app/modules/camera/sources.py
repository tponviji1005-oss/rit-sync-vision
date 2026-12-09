"""
RIT Sync Vision - Camera source resolution and allow-listing.

A client may only choose sources that cannot be abused to read arbitrary server files:
'synthetic', a device index, a network stream URL, a CSI camera, the fault simulator, or a
recorded clip inside RECORDINGS_DIR. Arbitrary GStreamer pipelines (gst://) are only accepted
from server configuration (CAMERA_URI / classroom settings), never from a request.
"""

from pathlib import Path
from urllib.parse import parse_qs, urlparse
from typing import Optional, Tuple, Union

from fastapi import HTTPException, status

from backend.app.core.config import settings

def videos_dir() -> Path:
    return Path(settings.RECORDINGS_DIR).resolve()


def classify(source: str, trusted: bool = False) -> Tuple[Union[int, str], str]:
    """Return (value for the camera adapter, kind). Raise 400 for anything not allowed.
    `trusted` = the value comes from server configuration, not from a client request."""
    s = (source or "").strip()
    if s.lower() == "synthetic":
        return "synthetic", "synthetic"
    if s.isdigit():
        return int(s), "device"
    low = s.lower()
    if low.startswith(("rtsp://", "rtsps://", "http://", "https://")):
        return s, "stream"
    if low.startswith("usb://"):
        return s, "device"
    if low.startswith("csi://"):
        return s, "csi"
    if low.startswith("sim://"):
        inner = (parse_qs(urlparse(s).query).get("inner") or [None])[0]
        if inner and not inner.lower().startswith("synthetic"):
            classify(inner, trusted)  # the simulated clip must itself be allowed
        return s, "simulator"
    if trusted and "://" in s:
        return s, s.split("://", 1)[0].lower()  # gst:// and registered custom drivers
    candidate = Path(s)
    if not candidate.is_absolute():
        candidate = videos_dir() / candidate
    candidate = candidate.resolve()
    if videos_dir() in candidate.parents and candidate.is_file():
        return str(candidate), "file"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="camera_source must be 'synthetic', a device index, a stream URL, csi://, sim://, "
        "or a clip in the recordings folder",
    )


def resolve(requested: Optional[str], classroom_stream_url: Optional[str]) -> Tuple[Union[int, str], str]:
    if requested:
        return classify(requested)
    if classroom_stream_url:
        return classify(classroom_stream_url, trusted=True)
    if settings.CAMERA_RTSP_STREAM_URL:
        return classify(settings.CAMERA_RTSP_STREAM_URL, trusted=True)
    return classify(settings.CAMERA_URI or "0", trusted=True)
