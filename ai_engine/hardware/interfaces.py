"""
RIT-Sync Vision - Hardware Abstraction Layer: interfaces.

Everything above this layer (camera adapter, AI pipeline, backend, UI) talks to these two
interfaces only. Moving from the Phase 1 laptop webcam to a classroom device means choosing a
different driver in configuration, or registering a new one; no other code changes.

Rules every driver must follow (checked by ai_engine/tests/test_hal_contract.py):
- open() returns False on failure and never raises.
- read() returns (True, BGR uint8 frame of shape (H, W, 3)) or (False, None); never raises.
- read() after close() returns (False, None). close() is idempotent.
- Frames live in memory only: a driver never records or buffers footage to disk.
- health() never raises and always reports at least {"driver", "status"}.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

import numpy as np

Frame = np.ndarray
ReadResult = Tuple[bool, Optional[Frame]]


@dataclass
class DeviceInfo:
    driver: str                 # registry name, e.g. "usb", "rtsp", "csi", "file", "synthetic", "sim"
    uri: str                    # what was opened, with any credentials redacted
    live: bool                  # True: real-time source (bounded by wall clock); False: media time
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None  # native frame rate if known
    extra: Dict[str, Any] = field(default_factory=dict)


class CaptureDevice(ABC):
    """A source of BGR frames: a camera, a stream, a file, or a simulator."""

    name = "capture"

    @abstractmethod
    def open(self) -> bool: ...

    @abstractmethod
    def read(self) -> ReadResult: ...

    @abstractmethod
    def close(self) -> None: ...

    @property
    @abstractmethod
    def is_open(self) -> bool: ...

    @abstractmethod
    def info(self) -> DeviceInfo: ...

    def health(self) -> Tuple[bool, Dict[str, Any]]:
        """Open (if needed), read one frame, report. Restores the previous open/closed state."""
        was_open = self.is_open
        try:
            if not was_open and not self.open():
                return False, {"driver": self.name, "status": "cannot_open"}
            ok, frame = self.read()
            if not ok or frame is None or frame.size == 0:
                return False, {"driver": self.name, "status": "unreadable_frame"}
            h, w = frame.shape[:2]
            return True, {"driver": self.name, "status": "ready", "resolution": f"{w}x{h}",
                          "live": self.info().live}
        except Exception as exc:  # health must never raise
            return False, {"driver": self.name, "status": "error", "error": type(exc).__name__}
        finally:
            if not was_open:
                self.close()


class IndicatorDevice(ABC):
    """The capture light required by the PRD (FR-006/FR-103): on while frames are captured."""

    name = "indicator"

    @abstractmethod
    def set(self, on: bool) -> None: ...

    @property
    @abstractmethod
    def is_on(self) -> bool: ...

    def on(self) -> None:
        self.set(True)

    def off(self) -> None:
        self.set(False)
