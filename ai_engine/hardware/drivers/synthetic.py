"""
Synthetic test feed: a moving grey disc on black. No face, no camera; for tests and demos.
"""

from typing import Optional

import cv2
import numpy as np

from ai_engine.hardware.interfaces import CaptureDevice, DeviceInfo, ReadResult


class SyntheticDevice(CaptureDevice):
    name = "synthetic"

    def __init__(self, width: int = 640, height: int = 480, fps: float = 15.0, frames: Optional[int] = None):
        self.width = min(int(width), 640)
        self.height = min(int(height), 480)
        self.fps = fps
        self.frames = frames  # None = endless
        self._open = False
        self._idx = 0

    def open(self) -> bool:
        self._open = True
        self._idx = 0
        return True

    def read(self) -> ReadResult:
        if not self._open or (self.frames is not None and self._idx >= self.frames):
            return False, None
        frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        cx = int((self._idx * 15) % self.width)
        cv2.circle(frame, (cx, self.height // 2), 30, (200, 200, 200), -1)
        self._idx += 1
        return True, frame

    def close(self) -> None:
        self._open = False

    @property
    def is_open(self) -> bool:
        return self._open

    def info(self) -> DeviceInfo:
        return DeviceInfo(driver=self.name, uri="synthetic", live=False, width=self.width, height=self.height,
                          fps=self.fps)
