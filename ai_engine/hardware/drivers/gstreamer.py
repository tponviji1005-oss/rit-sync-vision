"""
CSI ribbon-cable cameras on edge boards, through a GStreamer pipeline:

- Raspberry Pi (libcamera):  csi://0?platform=pi
- NVIDIA Jetson (Argus):     csi://0?platform=jetson
- Anything else:             gst://<full pipeline ending in appsink>

Needs an OpenCV build with GStreamer support (the pip wheel has none). health() and open()
report this cleanly instead of failing silently.
"""

from typing import Optional

import cv2

from ai_engine.hardware.drivers.opencv_capture import _OpenCVDevice
from ai_engine.hardware.interfaces import DeviceInfo


def gstreamer_available() -> bool:
    try:
        return any("GStreamer" in line and "YES" in line for line in cv2.getBuildInformation().splitlines())
    except Exception:
        return False


def csi_pipeline(sensor_id: int = 0, platform: str = "pi", width: int = 1280, height: int = 720, fps: int = 30) -> str:
    if platform == "jetson":
        return (
            f"nvarguscamerasrc sensor-id={sensor_id} ! video/x-raw(memory:NVMM),width={width},height={height},"
            f"framerate={fps}/1 ! nvvidconv ! video/x-raw,format=BGRx ! videoconvert ! video/x-raw,format=BGR "
            f"! appsink drop=true max-buffers=1"
        )
    # Pi: libcamerasrc opens the first camera. For a second sensor, pass a full gst:// pipeline
    # with camera-name set (see `libcamera-hello --list-cameras`).
    return (
        f"libcamerasrc ! video/x-raw,width={width},height={height},framerate={fps}/1 ! videoconvert "
        f"! video/x-raw,format=BGR ! appsink drop=true max-buffers=1"
    )


class GStreamerDevice(_OpenCVDevice):
    name = "gstreamer"

    def __init__(self, pipeline: str, label: Optional[str] = None):
        super().__init__(pipeline)
        self.label = label or "gst"

    def _make_capture(self) -> cv2.VideoCapture:
        return cv2.VideoCapture(self._target, cv2.CAP_GSTREAMER)

    def open(self) -> bool:
        if not gstreamer_available():
            return False
        return super().open()

    def health(self):
        if not gstreamer_available():
            return False, {"driver": self.name, "status": "unsupported",
                           "error": "OpenCV was built without GStreamer; install a GStreamer-enabled OpenCV on the device"}
        return super().health()

    def info(self) -> DeviceInfo:
        i = super().info()
        i.uri = self.label
        i.extra["gstreamer"] = gstreamer_available()
        return i


class CsiCameraDevice(GStreamerDevice):
    name = "csi"

    def __init__(self, sensor_id: int = 0, platform: str = "pi", width: int = 1280, height: int = 720, fps: int = 30):
        super().__init__(csi_pipeline(sensor_id, platform, width, height, fps), label=f"csi://{sensor_id}?platform={platform}")
