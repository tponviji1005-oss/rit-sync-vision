"""
Browser camera driver (ai_engine/hardware/drivers/browser_stream.py): channel behaviour,
untrusted-input limits, and how the camera adapter and pipeline treat a browser that stops sending.
The shared driver contract is covered in test_hal_contract.py.
"""

import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import cv2
import numpy as np
import pytest

from ai_engine.camera_input import CameraInputAdapter
from ai_engine.hardware import open_device
from ai_engine.hardware.drivers.browser_stream import (
    MAX_JPEG_BYTES, BrowserStreamDevice, InvalidStreamIdError, create_channel, get_channel, remove_channel,
)
from shared.constants import ReasonCode, SessionState
from shared.schemas import SessionContext


def _jpeg(value: int = 40, w: int = 320, h: int = 240) -> bytes:
    frame = np.full((h, w, 3), value, np.uint8)
    cv2.putText(frame, str(value), (20, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
    return cv2.imencode(".jpg", frame)[1].tobytes()


_threads = []  # producer threads; joined after each test so none outlives the test session


@pytest.fixture
def stream_id():
    sid = f"t-{uuid.uuid4().hex[:12]}"
    yield sid
    remove_channel(sid)  # producers stop when their channel closes
    while _threads:
        _threads.pop().join(timeout=5)


def _producer(channel, seconds: float, interval: float = 0.03):
    def run():
        end = time.time() + seconds
        i = 0
        while time.time() < end and not channel.closed:
            channel.push_jpeg(_jpeg(20 + (i % 200)))
            i += 1
            time.sleep(interval)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    _threads.append(t)
    return t


@pytest.mark.parametrize("bad", ["", "a" * 65, "../etc", "x y", "demo/1", None])
def test_stream_id_is_validated(bad):
    with pytest.raises(InvalidStreamIdError):
        BrowserStreamDevice(bad)
    with pytest.raises(InvalidStreamIdError):
        create_channel(bad)


def test_open_needs_a_connected_browser(stream_id):
    dev = BrowserStreamDevice(stream_id)
    assert dev.open() is False
    create_channel(stream_id)
    assert dev.open() is True
    remove_channel(stream_id)
    assert dev.is_open is False
    assert dev.read() == (False, None)


def test_reads_only_newest_frame_and_never_repeats(stream_id):
    ch = create_channel(stream_id)
    dev = BrowserStreamDevice(stream_id, read_timeout=0.2)
    assert dev.open()
    for v in (10, 100, 200):
        assert ch.push_jpeg(_jpeg(v))
    ok, frame = dev.read()
    assert ok and abs(int(frame[5, 5, 0]) - 200) < 10  # the newest frame
    assert ch.frames_dropped == 2
    assert dev.read() == (False, None)  # no new frame: a timed-out read, not a repeat
    assert dev.info().width == 320 and dev.info().height == 240 and dev.info().live is True


def test_untrusted_input_is_rejected(stream_id):
    ch = create_channel(stream_id, max_width=640, max_height=480)
    dev = BrowserStreamDevice(stream_id, read_timeout=0.2)
    dev.open()
    assert ch.push_jpeg(b"") is False
    assert ch.push_jpeg(b"x" * (MAX_JPEG_BYTES + 1)) is False
    assert ch.push_jpeg(b"not an image") is True  # accepted into the slot, rejected at decode
    assert dev.read() == (False, None)
    assert ch.push_jpeg(_jpeg(50, 1280, 720)) is True  # more pixels than allowed
    assert dev.read() == (False, None)
    assert ch.frames_rejected == 4
    assert ch.push_jpeg(_jpeg(50)) and dev.read()[0] is True


def test_channel_keeps_no_copy_after_handover(stream_id):
    ch = create_channel(stream_id)
    dev = BrowserStreamDevice(stream_id, read_timeout=0.2)
    dev.open()
    ch.push_jpeg(_jpeg())
    assert dev.read()[0]
    assert ch._jpeg is None


def test_new_connection_replaces_old_channel(stream_id):
    old = create_channel(stream_id)
    new = create_channel(stream_id)
    assert old.closed and not new.closed and get_channel(stream_id) is new


def test_registry_builds_browser_device():
    dev = open_device("browser://demo-7?ignored=1")
    assert isinstance(dev, BrowserStreamDevice) and dev.stream_id == "demo-7"
    with pytest.raises(InvalidStreamIdError):
        open_device("browser://../../x")


def test_adapter_streams_live_frames(stream_id):
    ch = create_channel(stream_id)
    _producer(ch, seconds=3)
    adapter = CameraInputAdapter(device=BrowserStreamDevice(stream_id))
    frames = sum(1 for _ in adapter.stream_frames(duration_seconds=1.5))
    assert adapter.is_live and adapter.fault is None
    assert frames >= 20


def test_browser_that_stops_sending_is_a_disconnect(stream_id):
    ch = create_channel(stream_id)
    _producer(ch, seconds=0.5)
    adapter = CameraInputAdapter(device=BrowserStreamDevice(stream_id, read_timeout=0.2))
    frames = sum(1 for _ in adapter.stream_frames(duration_seconds=10))
    assert frames > 0
    assert adapter.fault == ReasonCode.CAMERA_DISCONNECTED


def test_browser_disconnect_mid_capture_is_a_fault(stream_id):
    ch = create_channel(stream_id)
    _producer(ch, seconds=10)
    threading.Timer(0.6, remove_channel, args=(stream_id,)).start()
    adapter = CameraInputAdapter(device=BrowserStreamDevice(stream_id))
    started = time.time()
    frames = sum(1 for _ in adapter.stream_frames(duration_seconds=10))
    assert frames > 0 and time.time() - started < 5
    assert adapter.fault == ReasonCode.CAMERA_DISCONNECTED


def test_teacher_stop_ends_browser_capture(stream_id):
    ch = create_channel(stream_id)
    _producer(ch, seconds=10)
    adapter = CameraInputAdapter(device=BrowserStreamDevice(stream_id))
    threading.Timer(0.5, adapter.request_stop).start()
    sum(1 for _ in adapter.stream_frames(duration_seconds=10))
    assert adapter.stopped_by_teacher and adapter.fault is None


def test_pipeline_runs_over_browser_camera_and_fails_safely_on_disconnect(stream_id):
    from ai_engine.pipeline import AIEnginePipeline

    ctx = SessionContext(
        session_id="BROWSER-1", class_id="C", subject_id="S", teacher_id="T", permit_id="P", duration_seconds=30,
        permit_expires_at=(datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
    )
    ch = create_channel(stream_id)
    _producer(ch, seconds=0.8)
    adapter = CameraInputAdapter(device=BrowserStreamDevice(stream_id, read_timeout=0.2))
    result = AIEnginePipeline(encoder_backend="gradient").process_session(ctx, adapter, [], ["S1", "S2"])
    assert result.total_frames_processed > 0
    assert result.status == SessionState.FAILED
    assert ReasonCode.CAMERA_DISCONNECTED in result.fault_reasons
    assert all(c.candidate_state.value != "ABSENT" for c in result.candidates)


def test_enrolled_face_from_browser_camera_is_present_candidate(stream_id):
    """A real face sent the way the browser sends it (JPEG frames) goes through every stage."""
    sk_data = pytest.importorskip("skimage.data")
    from ai_engine.pipeline import AIEnginePipeline
    from shared.constants import AttendanceCandidateState
    from shared.schemas import EnrolledTemplate

    face = cv2.resize(cv2.cvtColor(sk_data.astronaut(), cv2.COLOR_RGB2BGR), (640, 480))
    pipeline = AIEnginePipeline(encoder_backend="gradient")
    usable = [d for d in pipeline.detector.detect_faces(face) if d.quality.is_usable]
    if not usable:
        pytest.skip("Sample face not usable under current quality thresholds")
    emb = pipeline.encoder.encode(usable[0].face_crop, enforce_quality=False)
    tmpl = EnrolledTemplate(student_id="S1", student_name="Astro", embedding=emb,
                            model_version=pipeline.encoder.model_version, created_at="2026-12-10T00:00:00Z")

    ch = create_channel(stream_id)
    rng = np.random.default_rng(0)

    def produce():
        end = time.time() + 10
        while time.time() < end and not ch.closed:
            noisy = np.clip(face.astype(np.int16) + rng.integers(-3, 4, face.shape), 0, 255).astype(np.uint8)
            ch.push_jpeg(cv2.imencode(".jpg", noisy, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes())
            time.sleep(0.05)
    t = threading.Thread(target=produce, daemon=True)
    t.start()
    _threads.append(t)

    ctx = SessionContext(
        session_id="BROWSER-2", class_id="C", subject_id="S", teacher_id="T", permit_id="P", duration_seconds=30,
        permit_expires_at=(datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
    )
    adapter = CameraInputAdapter(device=BrowserStreamDevice(stream_id))
    threading.Timer(2.5, adapter.request_stop).start()
    result = pipeline.process_session(ctx, adapter, [tmpl], ["S1", "S2"])

    assert result.total_frames_processed >= 10
    assert ReasonCode.CAMERA_DISCONNECTED not in (result.fault_reasons or [])
    states = {c.student_id: c.candidate_state for c in result.candidates}
    assert states["S1"] == AttendanceCandidateState.PRESENT_CANDIDATE
    assert states["S2"] == AttendanceCandidateState.NOT_OBSERVED
