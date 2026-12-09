"""
OpenCV-backed drivers: USB/UVC webcams, network streams (RTSP/HTTP) and recorded video files.
"""

import logging
import os
import re
from typing import Optional

import cv2

from ai_engine.hardware.interfaces import CaptureDevice, DeviceInfo, ReadResult

logger = logging.getLogger("rit_sync_vision.hardware.opencv")


def redact(uri: str) -> str:
    """Hide credentials in stream URLs (rtsp://user:pass@host -> rtsp://***@host)."""
    return re.sub(r"(://)[^/@]+@", r"\1***@", uri)


class _OpenCVDevice(CaptureDevice):
    live = True

    def __init__(self, target, width: Optional[int] = None, height: Optional[int] = None):
        self._target = target
        self._width = width
        self._height = height
        self._cap: Optional[cv2.VideoCapture] = None

    def _make_capture(self) -> cv2.VideoCapture:
        return cv2.VideoCapture(self._target)

    def open(self) -> bool:
        if self.is_open:
            return True
        try:
            cap = self._make_capture()
            if not cap.isOpened():
                cap.release()
                return False
            if self.live and self._width and self._height:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._height)
            self._cap = cap
            return True
        except Exception as exc:
            logger.error("%s open failed (%s)", self.name, type(exc).__name__)
            self._cap = None
            return False

    def read(self) -> ReadResult:
        if not self.is_open:
            return False, None
        try:
            ok, frame = self._cap.read()
        except Exception:
            return False, None
        if not ok or frame is None or frame.size == 0:
            return False, None
        if frame.ndim == 2:
            frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
        return True, frame

    def close(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None

    @property
    def is_open(self) -> bool:
        return self._cap is not None and self._cap.isOpened()

    def _props(self):
        if not self.is_open:
            return None, None, None
        w = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or None
        h = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or None
        fps = float(self._cap.get(cv2.CAP_PROP_FPS)) or None
        return w, h, fps

    def info(self) -> DeviceInfo:
        w, h, fps = self._props()
        return DeviceInfo(driver=self.name, uri=redact(str(self._target)), live=self.live, width=w, height=h, fps=fps)


class UsbCameraDevice(_OpenCVDevice):
    """USB/UVC camera by device index (the Phase 1 laptop webcam is index 0)."""

    name = "usb"

    def __init__(self, index: int = 0, width: Optional[int] = 640, height: Optional[int] = 480):
        super().__init__(int(index), width, height)


class NetworkStreamDevice(_OpenCVDevice):
    """IP camera or encoder over RTSP/RTSPS/HTTP(S) (e.g. rtsp://user:pass@10.0.0.5:554/stream1)."""

    name = "rtsp"

    def __init__(self, url: str, width: Optional[int] = None, height: Optional[int] = None):
        super().__init__(url, width, height)

    def _make_capture(self) -> cv2.VideoCapture:
        # Prefer TCP: classroom Wi-Fi drops UDP packets, which shows up as smeared frames
        os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
        return cv2.VideoCapture(self._target, cv2.CAP_FFMPEG)


class VideoFileDevice(_OpenCVDevice):
    """Recorded, authorized classroom clip. Processed in media time (as fast as possible)."""

    name = "file"
    live = False

    def __init__(self, path: str):
        super().__init__(str(path))

    def open(self) -> bool:
        if not os.path.isfile(self._target):
            return False
        return super().open()
