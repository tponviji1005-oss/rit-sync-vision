"""
Hardware Abstraction Layer contract tests.

Every capture driver must behave the same way (see ai_engine/hardware/interfaces.py). Drivers
that need hardware are tested when it is present:
    RIT_TEST_USB_INDEX=0            a USB/UVC camera
    RIT_TEST_RTSP_URL=rtsp://...    an IP camera
    RIT_TEST_CSI=pi|jetson          a CSI camera with GStreamer-enabled OpenCV
"""

import os
from datetime import datetime, timedelta, timezone

import cv2
import numpy as np
import pytest

from ai_engine.camera_input import CameraInputAdapter
from ai_engine.hardware import (
    CaptureDevice, IndicatorDevice, UnknownDeviceError, available_drivers, open_device, open_indicator, register_driver,
)
from ai_engine.hardware.drivers.browser_stream import BrowserStreamDevice, create_channel, remove_channel
from ai_engine.hardware.drivers.gstreamer import CsiCameraDevice, gstreamer_available
from ai_engine.hardware.drivers.indicators import LogIndicator, SysfsIndicator
from ai_engine.hardware.drivers.opencv_capture import NetworkStreamDevice, UsbCameraDevice, VideoFileDevice, redact
from ai_engine.hardware.drivers.simulator import SimulatedFaultDevice
from ai_engine.hardware.drivers.synthetic import SyntheticDevice
from shared.constants import ReasonCode, SessionState
from shared.schemas import SessionContext


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("hal") / "clip.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (320, 240))
    for i in range(20):
        frame = np.full((240, 320, 3), 40, np.uint8)
        cv2.putText(frame, str(i), (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
        writer.write(frame)
    writer.release()
    return str(path)


def _hardware_sources():
    out = []
    if os.getenv("RIT_TEST_USB_INDEX"):
        out.append(("usb", lambda _clip: UsbCameraDevice(int(os.environ["RIT_TEST_USB_INDEX"]))))
    if os.getenv("RIT_TEST_RTSP_URL"):
        out.append(("rtsp", lambda _clip: NetworkStreamDevice(os.environ["RIT_TEST_RTSP_URL"])))
    if os.getenv("RIT_TEST_CSI"):
        out.append(("csi", lambda _clip: CsiCameraDevice(0, os.environ["RIT_TEST_CSI"])))
    return out


_browser_producers = []  # (stream_id, thread): stopped after this module so none outlives the tests


@pytest.fixture(scope="module", autouse=True)
def _stop_browser_producers():
    yield
    for stream_id, thread in _browser_producers:
        remove_channel(stream_id)
        thread.join(timeout=5)
    _browser_producers.clear()


def _browser_device(_clip):
    """A browser camera with a background producer pushing JPEG frames, as the demo WebSocket does."""
    import itertools
    import threading
    import time
    import uuid

    stream_id = f"hal-{uuid.uuid4().hex[:12]}"
    channel = create_channel(stream_id)

    def produce():
        deadline = time.time() + 20
        for i in itertools.count():
            if channel.closed or time.time() > deadline:
                break
            frame = np.full((240, 320, 3), 40, np.uint8)
            cv2.putText(frame, str(i), (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
            channel.push_jpeg(cv2.imencode(".jpg", frame)[1].tobytes())
            time.sleep(0.02)
        remove_channel(stream_id)

    thread = threading.Thread(target=produce, daemon=True)
    thread.start()
    _browser_producers.append((stream_id, thread))
    return BrowserStreamDevice(stream_id)


DRIVERS = [
    ("synthetic", lambda _clip: SyntheticDevice(320, 240)),
    ("file", lambda clip: VideoFileDevice(clip)),
    ("sim-over-synthetic", lambda _clip: SimulatedFaultDevice(SyntheticDevice(320, 240), dark=0.5)),
    ("sim-over-file", lambda clip: SimulatedFaultDevice(VideoFileDevice(clip))),
    ("browser", _browser_device),
] + _hardware_sources()


# ---------------------------------------------------------------- driver contract

@pytest.mark.parametrize("name,factory", DRIVERS, ids=[d[0] for d in DRIVERS])
class TestCaptureContract:
    def test_open_read_close(self, name, factory, clip):
        dev: CaptureDevice = factory(clip)
        assert dev.is_open is False
        assert dev.read() == (False, None)  # read before open
        assert dev.open() is True and dev.is_open
        for _ in range(3):
            ok, frame = dev.read()
            assert ok is True
            assert isinstance(frame, np.ndarray) and frame.dtype == np.uint8
            assert frame.ndim == 3 and frame.shape[2] == 3 and frame.size > 0
        dev.close()
        dev.close()  # idempotent
        assert dev.is_open is False
        assert dev.read() == (False, None)

    def test_reopen(self, name, factory, clip):
        dev = factory(clip)
        assert dev.open() and dev.read()[0]
        dev.close()
        assert dev.open() and dev.read()[0]
        dev.close()

    def test_info_and_health(self, name, factory, clip):
        dev = factory(clip)
        info = dev.info()
        assert info.driver and isinstance(info.live, bool) and isinstance(info.uri, str)
        ok, details = dev.health()
        assert ok is True and details["status"] == "ready" and "driver" in details
        assert dev.is_open is False  # health restores the closed state


@pytest.mark.parametrize("dev", [
    VideoFileDevice("/nonexistent/clip.avi"),
    UsbCameraDevice(99999),
    SimulatedFaultDevice(SyntheticDevice(), fail_open=True),
    BrowserStreamDevice("no-such-browser-stream"),
], ids=["missing-file", "missing-usb", "sim-fail-open", "browser-not-connected"])
def test_unavailable_devices_fail_cleanly(dev):
    assert dev.open() is False
    assert dev.read() == (False, None)
    ok, details = dev.health()
    assert ok is False and details["status"] in ("cannot_open", "unreadable_frame", "unsupported")


def test_csi_without_gstreamer_reports_unsupported():
    if gstreamer_available():
        pytest.skip("this OpenCV has GStreamer")
    dev = CsiCameraDevice(0, "pi")
    assert dev.open() is False
    ok, details = dev.health()
    assert ok is False and details["status"] == "unsupported"


# ---------------------------------------------------------------- registry

@pytest.mark.parametrize("source,cls,live", [
    (0, UsbCameraDevice, True),
    ("1", UsbCameraDevice, True),
    ("usb://0", UsbCameraDevice, True),
    ("rtsp://user:secret@10.0.0.5:554/stream1", NetworkStreamDevice, True),
    ("https://cam.local/mjpeg", NetworkStreamDevice, True),
    ("csi://0?platform=jetson", CsiCameraDevice, True),
    ("synthetic", SyntheticDevice, False),
    ("sim://?disconnect_after=5", SimulatedFaultDevice, False),
    ("/videos/class.avi", VideoFileDevice, False),
    ("browser://demo-1", BrowserStreamDevice, True),
])
def test_registry_resolves_sources(source, cls, live):
    dev = open_device(source)
    assert isinstance(dev, cls)
    assert dev.info().live is live


def test_credentials_are_redacted():
    assert "secret" not in open_device("rtsp://user:secret@10.0.0.5/s").info().uri
    assert redact("rtsp://a:b@h/x") == "rtsp://***@h/x"


def test_unknown_scheme_is_rejected():
    with pytest.raises(UnknownDeviceError):
        open_device("thermal://0")


def test_custom_driver_registration():
    register_driver("fakecam", lambda uri, w, h, fps: SyntheticDevice(w, h, fps))
    dev = open_device("fakecam://bench-1", 320, 240)
    assert isinstance(dev, SyntheticDevice) and dev.width == 320
    assert "fakecam" in available_drivers()


def test_indicators(tmp_path):
    assert isinstance(open_indicator("log"), LogIndicator)
    assert open_indicator("none").is_on is False
    led = tmp_path / "brightness"
    ind = open_indicator(f"sysfs:{led}")
    assert isinstance(ind, SysfsIndicator)
    ind.on()
    assert led.read_text() == "1" and ind.is_on
    ind.off()
    assert led.read_text() == "0"
    with pytest.raises(UnknownDeviceError):
        open_indicator("laser:1")


# ---------------------------------------------------------------- adapter behaviour over the HAL

class RecordingIndicator(IndicatorDevice):
    name = "recording"

    def __init__(self):
        self.history = []

    def set(self, on: bool) -> None:
        self.history.append(on)

    @property
    def is_on(self) -> bool:
        return bool(self.history and self.history[-1])


def _run(adapter, seconds=30):
    frames = sum(1 for _ in adapter.stream_frames(duration_seconds=seconds))
    return frames


def test_indicator_on_during_capture_and_off_after():
    ind = RecordingIndicator()
    adapter = CameraInputAdapter(source="synthetic", indicator=ind)
    seen_on = []
    for i, _ts, _f in adapter.stream_frames(duration_seconds=1):
        seen_on.append(ind.is_on)
    assert seen_on and all(seen_on)
    assert ind.history[0] is True and ind.history[-1] is False


def test_indicator_off_after_fault():
    ind = RecordingIndicator()
    adapter = CameraInputAdapter(source="sim://?disconnect_after=5", indicator=ind)
    _run(adapter)
    assert adapter.fault == ReasonCode.CAMERA_DISCONNECTED
    assert ind.is_on is False


def test_disconnect_is_a_fault_not_a_normal_end():
    adapter = CameraInputAdapter(source="sim://?disconnect_after=12")
    frames = _run(adapter)
    assert frames == 12
    assert adapter.fault == ReasonCode.CAMERA_DISCONNECTED


def test_open_failure_is_a_fault():
    adapter = CameraInputAdapter(source="sim://?fail_open=1")
    assert _run(adapter) == 0
    assert adapter.fault == ReasonCode.CAMERA_DISCONNECTED


def test_single_dropped_frames_are_tolerated():
    adapter = CameraInputAdapter(source="sim://?drop_every=4", fps_target=15)
    frames = _run(adapter, seconds=10)
    assert adapter.fault is None
    assert frames >= 100  # 150 frame slots, every 4th read dropped and retried


def test_frozen_sensor_is_detected():
    adapter = CameraInputAdapter(source="sim://?freeze_after=5", fps_target=15, freeze_detect_seconds=2)
    frames = _run(adapter)
    assert adapter.fault == ReasonCode.CAMERA_FROZEN
    assert frames < 40


def test_recorded_clip_end_is_normal(clip):
    adapter = CameraInputAdapter(source=clip, fps_target=10)
    assert _run(adapter) == 20
    assert adapter.fault is None


def test_low_light_is_passed_through_for_the_quality_gate():
    dark = CameraInputAdapter(source="sim://?dark=0.1")
    bright = CameraInputAdapter(source="synthetic")
    d = next(iter(dark.stream_frames(1)))[2]
    b = next(iter(bright.stream_frames(1)))[2]
    assert d.mean() < b.mean() * 0.2


def test_pipeline_downgrades_candidates_on_hardware_fault():
    from ai_engine.pipeline import AIEnginePipeline

    ctx = SessionContext(
        session_id="HAL-1", class_id="C", subject_id="S", teacher_id="T", permit_id="P", duration_seconds=30,
        permit_expires_at=(datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
    )
    pipeline = AIEnginePipeline(encoder_backend="gradient")
    result = pipeline.process_session(ctx, CameraInputAdapter(source="sim://?disconnect_after=10"), [], ["S1", "S2"])
    assert result.status == SessionState.FAILED
    assert ReasonCode.CAMERA_DISCONNECTED in result.fault_reasons
    assert all(c.candidate_state.value != "ABSENT" for c in result.candidates)
