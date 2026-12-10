"""
Browser camera driver: frames from a web page's camera (getUserMedia), pushed to the backend.

The browser captures the camera and sends JPEG frames over a connection the backend owns
(the demo dashboard's WebSocket). The backend puts each frame into a named in-memory channel;
this driver reads from that channel, so the AI pipeline treats a laptop camera opened in the
browser exactly like a USB, RTSP or CSI camera.

    browser://<stream_id>        stream_id: 1-64 characters of A-Z a-z 0-9 _ -

Producer side (the code that receives frames from the browser):

    channel = create_channel(stream_id)
    channel.push_jpeg(data)      # for each frame received; returns False if rejected
    remove_channel(stream_id)    # when the browser disconnects: the capture ends as a fault

Rules, on top of the HAL contract:
- Frames live in memory only. The channel keeps the newest frame and nothing else: when the
  pipeline is slower than the browser, older frames are dropped, never queued or written.
- read() waits up to `read_timeout` seconds for a frame it has not returned before. A browser that
  stops sending therefore shows up as failed reads, which the camera adapter turns into
  CAMERA_DISCONNECTED after a few in a row.
- Input from the browser is untrusted: oversized payloads, data that is not an image and images
  larger than the configured maximum are rejected and counted, never decoded into the pipeline.
"""

import re
import threading
import time
from typing import Dict, Optional

import cv2
import numpy as np

from ai_engine.hardware.interfaces import CaptureDevice, DeviceInfo, ReadResult

STREAM_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

MAX_JPEG_BYTES = 2 * 1024 * 1024    # 2 MiB per frame
MAX_FRAME_WIDTH = 1920
MAX_FRAME_HEIGHT = 1080


class InvalidStreamIdError(ValueError):
    pass


def _check_stream_id(stream_id: str) -> str:
    if not isinstance(stream_id, str) or not STREAM_ID_RE.match(stream_id):
        raise InvalidStreamIdError("stream_id must be 1-64 characters of A-Z a-z 0-9 _ -")
    return stream_id


class BrowserFrameChannel:
    """Holds the newest frame from one browser camera, in memory only."""

    def __init__(self, stream_id: str, max_bytes: int = MAX_JPEG_BYTES,
                 max_width: int = MAX_FRAME_WIDTH, max_height: int = MAX_FRAME_HEIGHT):
        self.stream_id = _check_stream_id(stream_id)
        self.max_bytes = max_bytes
        self.max_width = max_width
        self.max_height = max_height
        self._cond = threading.Condition()
        self._jpeg: Optional[bytes] = None
        self._seq = 0
        self._closed = False
        self.created_at = time.time()
        self.last_frame_at: Optional[float] = None
        self.frames_received = 0
        self.frames_dropped = 0     # replaced by a newer frame before the pipeline read them
        self.frames_rejected = 0    # too large, not an image, or too many pixels

    # ---------------------------------------------------------------- producer side
    def push_jpeg(self, data: bytes) -> bool:
        """Offer one encoded frame (JPEG, or PNG/WebP). Returns False if it was rejected."""
        if self._closed:
            return False
        if not isinstance(data, (bytes, bytearray, memoryview)) or not (0 < len(data) <= self.max_bytes):
            with self._cond:
                self.frames_rejected += 1
            return False
        with self._cond:
            if self._jpeg is not None:
                self.frames_dropped += 1
            self._jpeg = bytes(data)
            self._seq += 1
            self.frames_received += 1
            self.last_frame_at = time.time()
            self._cond.notify_all()
        return True

    def close(self) -> None:
        """The browser went away. Readers see failed reads from now on."""
        with self._cond:
            self._closed = True
            self._jpeg = None
            self._cond.notify_all()

    @property
    def closed(self) -> bool:
        return self._closed

    # ---------------------------------------------------------------- consumer side
    def wait_newer(self, after_seq: int, timeout: float):
        """Return (seq, jpeg bytes) for a frame newer than `after_seq`, or (after_seq, None)."""
        deadline = time.monotonic() + max(0.0, timeout)
        with self._cond:
            while not self._closed and (self._jpeg is None or self._seq <= after_seq):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return after_seq, None
                self._cond.wait(remaining)
            if self._closed:
                return after_seq, None
            data = self._jpeg
            self._jpeg = None  # handed over: the channel keeps no copy
            return self._seq, data

    def decode(self, data: bytes) -> Optional[np.ndarray]:
        """Decode to a BGR uint8 frame, or None (and count a rejection) if it is not acceptable."""
        frame = None
        try:
            buf = np.frombuffer(data, dtype=np.uint8)
            frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        except Exception:
            frame = None
        if (frame is None or frame.ndim != 3 or frame.shape[2] != 3 or frame.size == 0
                or frame.shape[1] > self.max_width or frame.shape[0] > self.max_height):
            with self._cond:
                self.frames_rejected += 1
            return None
        return frame

    def stats(self) -> Dict[str, object]:
        return {
            "stream_id": self.stream_id,
            "closed": self._closed,
            "frames_received": self.frames_received,
            "frames_dropped": self.frames_dropped,
            "frames_rejected": self.frames_rejected,
            "seconds_since_last_frame": (round(time.time() - self.last_frame_at, 2)
                                         if self.last_frame_at else None),
        }


_channels: Dict[str, BrowserFrameChannel] = {}
_channels_lock = threading.Lock()


def create_channel(stream_id: str, **limits) -> BrowserFrameChannel:
    """Register the channel for a browser stream. Replaces (and closes) an older one with that id."""
    channel = BrowserFrameChannel(stream_id, **limits)
    with _channels_lock:
        old = _channels.get(stream_id)
        _channels[stream_id] = channel
    if old is not None:
        old.close()
    return channel


def get_channel(stream_id: str) -> Optional[BrowserFrameChannel]:
    with _channels_lock:
        return _channels.get(stream_id)


def remove_channel(stream_id: str) -> None:
    with _channels_lock:
        channel = _channels.pop(stream_id, None)
    if channel is not None:
        channel.close()


class BrowserStreamDevice(CaptureDevice):
    """A browser camera, read through its frame channel."""

    name = "browser"
    live = True

    def __init__(self, stream_id: str, read_timeout: float = 1.0):
        self.stream_id = _check_stream_id(stream_id)
        self.read_timeout = read_timeout
        self._channel: Optional[BrowserFrameChannel] = None
        self._last_seq = 0
        self._width: Optional[int] = None
        self._height: Optional[int] = None

    def open(self) -> bool:
        if self.is_open:
            return True
        channel = get_channel(self.stream_id)
        if channel is None or channel.closed:
            return False
        self._channel = channel
        self._last_seq = 0
        return True

    def read(self) -> ReadResult:
        channel = self._channel
        if channel is None or channel.closed:
            return False, None
        try:
            seq, data = channel.wait_newer(self._last_seq, self.read_timeout)
            if data is None:
                return False, None
            self._last_seq = seq
            frame = channel.decode(data)
            del data
            if frame is None:
                return False, None
            self._height, self._width = frame.shape[:2]
            return True, frame
        except Exception:
            return False, None

    def close(self) -> None:
        self._channel = None  # the channel belongs to the producer; it stays for a reopen

    @property
    def is_open(self) -> bool:
        return self._channel is not None and not self._channel.closed

    def info(self) -> DeviceInfo:
        channel = self._channel or get_channel(self.stream_id)
        extra = channel.stats() if channel is not None else {"stream_id": self.stream_id, "connected": False}
        return DeviceInfo(driver=self.name, uri=f"browser://{self.stream_id}", live=True,
                          width=self._width, height=self._height, fps=None, extra=extra)
