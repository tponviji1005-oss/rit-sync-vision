"""
RIT-Sync Vision - Hardware Abstraction Layer: driver registry.

One string selects the capture device, from configuration (CAMERA_URI) or a request:

    0, 1, ...                         USB/UVC camera by index (laptop webcam = 0)
    usb://0                           same, explicit
    rtsp://user:pass@host/stream      IP camera (also rtsps://, http://, https://)
    csi://0?platform=pi|jetson        CSI camera on Raspberry Pi or Jetson (GStreamer)
    gst://<pipeline ... ! appsink>    any GStreamer pipeline
    synthetic                         synthetic test feed
    sim://?disconnect_after=40&...    fault-injecting simulator (see drivers/simulator.py)
    browser://<stream_id>             a web page's camera, frames pushed by the backend (drivers/browser_stream.py)
    /path/to/clip.avi                 recorded video file

New hardware plugs in with register_driver("mycam", factory), then CAMERA_URI=mycam://...
Indicators the same way: log, none, gpio:<pin>, sysfs:<path> (CAPTURE_INDICATOR).
"""

from typing import Callable, Dict, Union
from urllib.parse import parse_qs, urlparse

from ai_engine.hardware.drivers.browser_stream import BrowserStreamDevice
from ai_engine.hardware.drivers.gstreamer import CsiCameraDevice, GStreamerDevice
from ai_engine.hardware.drivers.indicators import GpioIndicator, LogIndicator, NullIndicator, SysfsIndicator
from ai_engine.hardware.drivers.opencv_capture import NetworkStreamDevice, UsbCameraDevice, VideoFileDevice
from ai_engine.hardware.drivers.simulator import SimulatedFaultDevice
from ai_engine.hardware.drivers.synthetic import SyntheticDevice
from ai_engine.hardware.interfaces import CaptureDevice, IndicatorDevice

# factory(uri, width, height, fps) -> CaptureDevice
DeviceFactory = Callable[[str, int, int, float], CaptureDevice]
_custom_drivers: Dict[str, DeviceFactory] = {}


class UnknownDeviceError(ValueError):
    pass


def register_driver(scheme: str, factory: DeviceFactory) -> None:
    """Add a driver for a new kind of hardware, selected by `<scheme>://...`."""
    _custom_drivers[scheme.lower()] = factory


def _q(query: Dict[str, list], key: str, cast=str, default=None):
    vals = query.get(key)
    return cast(vals[0]) if vals else default


def open_device(source: Union[int, str], width: int = 640, height: int = 480, fps: float = 15.0) -> CaptureDevice:
    """Build (but do not open) the capture device for a source string."""
    if isinstance(source, int):
        return UsbCameraDevice(source, width, height)
    s = str(source).strip()
    if s.isdigit():
        return UsbCameraDevice(int(s), width, height)
    if s.lower() == "synthetic":
        return SyntheticDevice(width, height, fps)

    scheme = s.split("://", 1)[0].lower() if "://" in s else ""
    if scheme in _custom_drivers:
        return _custom_drivers[scheme](s, width, height, fps)
    if scheme in ("rtsp", "rtsps", "http", "https"):
        return NetworkStreamDevice(s)
    if scheme == "browser":
        return BrowserStreamDevice(s.split("://", 1)[1].split("?", 1)[0])
    if scheme == "usb":
        return UsbCameraDevice(int(s.split("://", 1)[1] or 0), width, height)
    if scheme == "gst":
        return GStreamerDevice(s.split("://", 1)[1])
    if scheme == "csi":
        u = urlparse(s)
        q = parse_qs(u.query)
        return CsiCameraDevice(
            sensor_id=int(u.netloc or 0),
            platform=_q(q, "platform", str, "pi"),
            width=_q(q, "width", int, 1280),
            height=_q(q, "height", int, 720),
            fps=_q(q, "fps", int, 30),
        )
    if scheme == "sim":
        q = parse_qs(urlparse(s).query)
        inner = open_device(_q(q, "inner", str, "synthetic"), width, height, fps)
        return SimulatedFaultDevice(
            inner,
            disconnect_after=_q(q, "disconnect_after", int),
            fail_open=_q(q, "fail_open", lambda v: v not in ("0", "false"), False),
            freeze_after=_q(q, "freeze_after", int),
            drop_every=_q(q, "drop_every", int),
            dark=_q(q, "dark", float),
        )
    if scheme:
        raise UnknownDeviceError(f"No capture driver registered for '{scheme}://'")
    return VideoFileDevice(s)


def open_indicator(spec: str = "log") -> IndicatorDevice:
    s = (spec or "log").strip()
    kind, _, arg = s.partition(":")
    kind = kind.lower()
    if kind == "log":
        return LogIndicator()
    if kind == "none":
        return NullIndicator()
    if kind == "gpio":
        return GpioIndicator(int(arg))
    if kind == "sysfs":
        return SysfsIndicator(arg)
    raise UnknownDeviceError(f"Unknown capture indicator '{spec}'")


def available_drivers() -> Dict[str, str]:
    from ai_engine.hardware.drivers.gstreamer import gstreamer_available

    drivers = {
        "usb": "USB/UVC camera (index)",
        "rtsp": "IP camera over RTSP/HTTP",
        "file": "recorded video file",
        "synthetic": "synthetic test feed",
        "sim": "fault-injecting simulator",
        "browser": "web page camera (frames pushed from the browser)",
        "csi": "CSI camera via GStreamer" + ("" if gstreamer_available() else " (unavailable: no GStreamer in OpenCV)"),
        "gst": "custom GStreamer pipeline" + ("" if gstreamer_available() else " (unavailable)"),
    }
    drivers.update({k: "custom driver" for k in _custom_drivers})
    return drivers
