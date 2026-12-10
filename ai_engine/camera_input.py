"""
RIT-Sync Vision - Camera Input Adapter
Author: Paul Bryton Raj (AI & System Lead)

Bounded, privacy-safe frame streaming for one capture window, on top of the Hardware
Abstraction Layer (ai_engine/hardware). The adapter never talks to hardware directly: a
CaptureDevice supplies frames and an IndicatorDevice drives the capture light. Any source
string the HAL registry understands works here:

    0 (laptop webcam), rtsp://..., csi://0?platform=pi, gst://..., synthetic, sim://..., clip.avi

Timing: live sources are bounded by wall-clock time; recorded and synthetic sources by media
time (frame_index / fps), processed as fast as possible.

Faults are reported through `fault` (a ReasonCode), never as a silent normal end:
- CAMERA_DISCONNECTED: the device will not open, or reads keep failing
  (live links may drop single frames: up to `max_consecutive_read_failures` are tolerated)
- CAMERA_FROZEN: a live/simulated source delivers the identical frame for `freeze_detect_frames`
A teacher stop is requested with `request_stop()`.

Privacy rule: raw frames are held in memory only during processing and discarded immediately.

Extension: subclasses may still override `start_capture`, `_read_frame` and `stop_capture`, but
new hardware should be added as a HAL driver (ai_engine.hardware.register_driver) instead.
"""

import logging
import os
import threading
import time
from typing import Generator, Optional, Tuple, Union

import cv2
import numpy as np

from ai_engine.hardware import CaptureDevice, IndicatorDevice, open_device, open_indicator
from shared.constants import ReasonCode

logger = logging.getLogger("rit_sync_vision.camera_input")


class _DeviceHandle:
    """Minimal cv2.VideoCapture-like view of a CaptureDevice (keeps old subclass hooks working)."""

    def __init__(self, device: CaptureDevice):
        self.device = device

    def isOpened(self) -> bool:
        return self.device.is_open

    def read(self):
        return self.device.read()

    def get(self, prop) -> float:
        if prop == cv2.CAP_PROP_FPS:
            return float(self.device.info().fps or 0.0)
        return 0.0

    def release(self) -> None:
        self.device.close()


class CameraInputAdapter:
    """
    Abstracted video input for classroom capture: startup, bounded windows, faults,
    teacher stop and frame yielding, over any HAL CaptureDevice.
    """

    SOURCE_SYNTHETIC = "synthetic"
    SOURCE_FILE = "file"
    SOURCE_LIVE = "live"

    def __init__(
        self,
        source: Union[int, str] = 0,
        fps_target: int = 15,
        capture_width: int = 640,
        capture_height: int = 480,
        device: Optional[CaptureDevice] = None,
        indicator: Optional[IndicatorDevice] = None,
        max_consecutive_read_failures: int = 3,
        freeze_detect_seconds: float = 10.0,
    ):
        """
        :param source: HAL source string or device index (see module docstring)
        :param device: an already-built CaptureDevice (overrides `source`)
        :param indicator: capture light; default from CAPTURE_INDICATOR (log | none | gpio:<pin> | sysfs:<path>)
        :param max_consecutive_read_failures: dropped reads tolerated on non-file sources before a fault
        :param freeze_detect_seconds: identical frames for this long (at fps_target) => CAMERA_FROZEN
        """
        self.source = source
        self.fps_target = fps_target if fps_target > 0 else 15
        self.capture_width = capture_width
        self.capture_height = capture_height
        self.device: CaptureDevice = device or open_device(source, capture_width, capture_height, self.fps_target)
        self.indicator: IndicatorDevice = indicator or open_indicator(os.getenv("CAPTURE_INDICATOR", "log"))
        self.max_consecutive_read_failures = max(1, int(max_consecutive_read_failures))
        self.freeze_detect_frames = max(2, int(freeze_detect_seconds * self.fps_target))

        info = self.device.info()
        inner = info.extra.get("inner") if info.driver == "sim" else info.driver
        if info.live:
            self.source_kind = self.SOURCE_LIVE
        elif inner == "synthetic":
            self.source_kind = self.SOURCE_SYNTHETIC
        else:
            self.source_kind = self.SOURCE_FILE
        if self.source_kind == self.SOURCE_SYNTHETIC:
            self.capture_width = min(capture_width, 640)
            self.capture_height = min(capture_height, 480)

        self._cap: Optional[_DeviceHandle] = None
        self._is_capturing = False
        self._stop_event = threading.Event()

        # Session outcome flags (reset on each start_capture)
        self.fault: Optional[ReasonCode] = None
        self.stopped_by_teacher = False

    # Backwards-compatible alias
    @property
    def _is_synthetic(self) -> bool:
        return self.source_kind == self.SOURCE_SYNTHETIC

    @property
    def is_live(self) -> bool:
        return self.source_kind == self.SOURCE_LIVE

    def check_health(self) -> Tuple[bool, dict]:
        """
        Is the source reachable and does it deliver valid frames?
        :return: (is_healthy, details) with details["source"], ["driver"], ["status"], ...
        """
        ok, details = self.device.health()
        details = {"source": self.source_kind, **details}
        if not ok and "error" not in details:
            details["error"] = {
                "cannot_open": "Failed to open video capture device/file",
                "unreadable_frame": "Device opened but failed to read initial frame",
            }.get(details.get("status"), "Camera not ready")
        return ok, details

    def start_capture(self) -> bool:
        """Opens the capture device and switches the capture indicator on."""
        self.fault = None
        self.stopped_by_teacher = False
        self._stop_event.clear()

        if not self.device.open():
            logger.error("Could not open capture device (%s).", self.device.name)
            self._cap = None
            self._is_capturing = False
            self.fault = ReasonCode.CAMERA_DISCONNECTED
            return False

        self._cap = _DeviceHandle(self.device)
        self._is_capturing = True
        self.indicator.on()
        logger.info("Capture started on %s device.", self.device.name)
        return True

    def request_stop(self):
        """Teacher-initiated stop. Safe to call from another thread."""
        self._stop_event.set()

    def stop_capture(self):
        """Releases the device and switches the capture indicator off."""
        self._is_capturing = False
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception as e:
                logger.warning("Error releasing camera: %s", type(e).__name__)
            finally:
                self._cap = None
        try:
            self.indicator.off()
        except Exception as e:
            logger.warning("Capture indicator error: %s", type(e).__name__)
        logger.info("Capture stopped and resources released.")

    def _synthetic_frame(self, frame_idx: int) -> np.ndarray:
        """Kept for compatibility; the synthetic HAL driver now draws the frames."""
        frame = np.zeros((self.capture_height, self.capture_width, 3), dtype=np.uint8)
        cx = int((frame_idx * 15) % self.capture_width)
        cv2.circle(frame, (cx, self.capture_height // 2), 30, (200, 200, 200), -1)
        return frame

    def _read_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._cap is None or not self._cap.isOpened():
            return False, None
        return self._cap.read()

    @staticmethod
    def _signature(frame: np.ndarray) -> bytes:
        small = cv2.resize(frame, (16, 12), interpolation=cv2.INTER_AREA)
        return small.tobytes()

    def stream_frames(
        self, duration_seconds: float = 30
    ) -> Generator[Tuple[int, float, np.ndarray], None, None]:
        """
        Yields (frame_index, timestamp, frame_bgr) within a bounded duration window.
        Stops when the window ends, the teacher requests a stop, the source ends, or a fault occurs.
        After the generator finishes, inspect `fault` and `stopped_by_teacher`.
        """
        if not self._is_capturing:
            if not self.start_capture():
                return

        frame_interval = 1.0 / self.fps_target
        start_time = time.time()
        frame_idx = 0

        # For recorded video, sample frames to approximate fps_target in media time.
        file_stride = 1
        file_fps = self.fps_target
        if self.source_kind == self.SOURCE_FILE and self._cap is not None:
            native_fps = self._cap.get(cv2.CAP_PROP_FPS) or 0.0
            if native_fps > 0:
                file_fps = native_fps
                file_stride = max(1, int(round(native_fps / self.fps_target)))
        raw_idx = 0
        failures = 0
        last_sig: Optional[bytes] = None
        same_count = 0

        try:
            while self._is_capturing:
                if self._stop_event.is_set():
                    self.stopped_by_teacher = True
                    logger.info("Capture stopped by teacher request.")
                    break

                # Elapsed time: wall clock for live cameras, media time otherwise
                if self.is_live:
                    elapsed = time.time() - start_time
                elif self.source_kind == self.SOURCE_FILE:
                    elapsed = raw_idx / file_fps
                else:
                    elapsed = frame_idx * frame_interval
                if elapsed >= duration_seconds:
                    logger.info("Bounded capture window of %ss reached.", duration_seconds)
                    break

                loop_start = time.time()

                if self._cap is None or not self._cap.isOpened():
                    logger.error("Camera disconnected during capture session.")
                    self.fault = ReasonCode.CAMERA_DISCONNECTED
                    break
                ret, frame = self._read_frame()
                raw_idx += 1
                # Skip frames for recorded video to honour fps_target
                while ret and self.source_kind == self.SOURCE_FILE and (raw_idx - 1) % file_stride != 0:
                    ret, frame = self._read_frame()
                    raw_idx += 1

                if not ret or frame is None or frame.size == 0:
                    if self.source_kind == self.SOURCE_FILE:
                        if frame_idx > 0:
                            logger.info("End of recorded video reached.")
                        else:
                            logger.error("Recorded video has no readable frame.")
                            self.fault = ReasonCode.CAMERA_DISCONNECTED
                        break
                    failures += 1
                    if failures >= self.max_consecutive_read_failures:
                        logger.error("Camera stopped delivering frames; treating as disconnection.")
                        self.fault = ReasonCode.CAMERA_DISCONNECTED
                        break
                    continue  # tolerate a dropped frame on a live link
                failures = 0

                if self.source_kind != self.SOURCE_FILE:
                    sig = self._signature(frame)
                    same_count = same_count + 1 if sig == last_sig else 1
                    last_sig = sig
                    if same_count >= self.freeze_detect_frames:
                        logger.error("Camera delivers an identical frame repeatedly; sensor frozen.")
                        self.fault = ReasonCode.CAMERA_FROZEN
                        break

                yield frame_idx, time.time(), frame
                frame_idx += 1

                if self.is_live:
                    sleep_time = frame_interval - (time.time() - loop_start)
                    if sleep_time > 0:
                        time.sleep(sleep_time)

        finally:
            self.stop_capture()
