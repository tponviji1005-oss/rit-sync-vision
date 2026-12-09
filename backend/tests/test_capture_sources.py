"""
Which camera sources a capture request may use (HAL source strings, allow-listed).
"""

import pytest
from fastapi import HTTPException

from backend.app.core.config import settings
from backend.app.modules.camera import sources


@pytest.fixture
def recordings(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "RECORDINGS_DIR", str(tmp_path))
    (tmp_path / "class.avi").write_bytes(b"x")
    return tmp_path


@pytest.mark.parametrize("value,kind", [
    ("synthetic", "synthetic"),
    ("0", "device"),
    ("usb://1", "device"),
    ("rtsp://cam.local/stream", "stream"),
    ("https://cam.local/mjpeg", "stream"),
    ("csi://0?platform=pi", "csi"),
    ("sim://?disconnect_after=10", "simulator"),
])
def test_allowed_request_sources(value, kind):
    assert sources.classify(value)[1] == kind


def test_recorded_clip_inside_recordings(recordings):
    value, kind = sources.classify("class.avi")
    assert kind == "file" and value.endswith("class.avi")


@pytest.mark.parametrize("value", [
    "/etc/passwd", "../../requirements.txt", "gst://videotestsrc ! appsink", "mycam://1", "sim://?inner=/etc/passwd",
])
def test_rejected_request_sources(value, recordings):
    with pytest.raises(HTTPException) as exc:
        sources.classify(value)
    assert exc.value.status_code == 400


def test_server_config_may_use_gstreamer_pipelines():
    assert sources.classify("gst://videotestsrc ! appsink", trusted=True)[1] == "gst"


def test_default_source_comes_from_camera_uri(monkeypatch):
    monkeypatch.setattr(settings, "CAMERA_RTSP_STREAM_URL", "")
    monkeypatch.setattr(settings, "CAMERA_URI", "csi://0?platform=jetson")
    assert sources.resolve(None, None) == ("csi://0?platform=jetson", "csi")
    assert sources.resolve(None, "rtsp://room-101/stream")[1] == "stream"
    assert sources.resolve("synthetic", "rtsp://room-101/stream")[1] == "synthetic"
