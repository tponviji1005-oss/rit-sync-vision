# RIT-Sync Vision: Hardware Integration Guide

**Audience:** whoever connects RIT-Sync Vision to a classroom camera or edge device.
**Status:** Phase 1 runs on a laptop webcam. The software is built so the move to classroom hardware is a configuration change, plus at most one new driver file.

---

## 1. How the software reaches hardware

```text
Teacher web app ──HTTP──▶ FastAPI backend ──▶ AI engine pipeline ──▶ CameraInputAdapter
                                                                        │
                                              Hardware Abstraction Layer (ai_engine/hardware)
                                     ┌──────────────┬──────────────┬──────────────┬──────────────┐
                                  USB webcam     RTSP/IP cam    CSI camera    Video file    Simulator
                                  (laptop)       (classroom)    (Pi/Jetson)   (tests)       (faults)
                                                                        │
                                                     IndicatorDevice: capture light (log / GPIO / sysfs)
```

Nothing above the HAL opens a camera. The adapter asks the HAL registry for a `CaptureDevice` from one source string and for an `IndicatorDevice`, then streams frames. The adapter enforces the capture window, teacher stop, fault reporting and frozen-sensor detection the same way for every device.

## 2. Choosing the device: configuration only

| Setting | Where | Example | Meaning |
|---|---|---|---|
| `CAMERA_URI` | backend `.env` | `0` | Default capture source for every classroom |
| Classroom camera URL | Classes page or `PUT /api/v1/classrooms/{id}` | `rtsp://user:pass@10.0.5.21/stream1` | Per-room source; overrides `CAMERA_URI` |
| `camera_source` | capture request | `synthetic` | One-off source for a single run (allow-listed, see §4) |
| `CAPTURE_INDICATOR` | backend environment | `gpio:17` | Capture light driver |
| `RECORDINGS_DIR` | backend `.env` | `./recordings` | Folder of authorized clips a capture may read |

Source strings understood by the registry (`ai_engine/hardware/registry.py`):

| Source | Driver | Typical hardware |
|---|---|---|
| `0`, `1`, `usb://0` | `usb` | Laptop webcam, USB/UVC classroom camera |
| `rtsp://…`, `rtsps://…`, `http(s)://…` | `rtsp` | IP camera, NVR channel, MJPEG stream. TCP transport is used by default |
| `csi://0?platform=pi` | `csi` | Raspberry Pi camera module (libcamera) |
| `csi://0?platform=jetson` | `csi` | Jetson CSI camera (Argus) |
| `gst://<pipeline> ! appsink` | `gstreamer` | Any other GStreamer source (server configuration only) |
| `synthetic` | `synthetic` | Test feed, no camera |
| `sim://?disconnect_after=40&freeze_after=…&drop_every=…&dark=…&fail_open=1&inner=<source>` | `sim` | Fault injection on top of any source |
| `browser://<stream_id>` | `browser` | A web page's camera (laptop demo): the backend pushes the browser's JPEG frames into an in-memory channel; newest frame only, untrusted input size-checked, a browser that stops sending becomes `CAMERA_DISCONNECTED` |
| path to a clip | `file` | Authorized recorded footage |

Stream credentials are redacted (`rtsp://***@host`) in every API response and log line.

## 3. Moving to a classroom device: checklist

1. **Pick the camera type** and confirm the source string works on the device:
   ```bash
   python -c "from ai_engine.hardware import open_device; print(open_device('rtsp://…').health())"
   ```
2. **CSI cameras need OpenCV built with GStreamer.** The pip wheel has none; `GET /api/v1/ai/hardware` then shows `csi … (unavailable)`. Install the distribution's OpenCV (`apt install python3-opencv` on Raspberry Pi OS, the JetPack OpenCV on Jetson) in place of `opencv-python-headless`.
3. **Set the capture light:** `CAPTURE_INDICATOR=gpio:17` (gpiozero, Pi) or `sysfs:/sys/class/leds/<led>/brightness`.
4. **Set `CAMERA_URI`** for the device, or a camera URL per classroom.
5. **Check System Status** in the web app: the "Capture device (HAL)" row must say Operational with the expected resolution.
6. **Run the contract tests on the device** with the hardware attached:
   ```bash
   RIT_TEST_USB_INDEX=0 python -m pytest ai_engine/tests/test_hal_contract.py
   RIT_TEST_RTSP_URL=rtsp://… python -m pytest ai_engine/tests/test_hal_contract.py
   RIT_TEST_CSI=pi python -m pytest ai_engine/tests/test_hal_contract.py
   ```
7. **Measure** with `scripts/evaluate_ai.py` and the checklists in `HARDWARE_READINESS.md` §2–3 (face size per seat zone, ms per frame, memory, thermal).

## 4. Safety rules the HAL keeps

- **No permit, no camera.** The backend validates the capture permit before any device is opened.
- **Frames stay in memory.** No driver records or buffers footage to disk; `PrivacyAuditor` fails if media appears under `storage/` or `logs/`. Recorded clips are inputs and live only in `RECORDINGS_DIR`.
- **Faults are never a normal end:**

  | Situation | Result |
  |---|---|
  | Device will not open | `FAILED`, `CAMERA_DISCONNECTED` |
  | Reads keep failing (3 in a row) | `FAILED`, `CAMERA_DISCONNECTED`. A single dropped frame on a live link is tolerated |
  | Identical frames for 10 s | `FAILED`, `CAMERA_FROZEN` |
  | End of a recorded clip | `COMPLETED` |
  | Teacher stop | `STOPPED`, `CAPTURE_STOPPED_BY_TEACHER` |

  On `FAILED`, every present candidate is downgraded to `NEEDS_REVIEW`, and nobody is ever marked absent.
- **The capture light** is switched on after the device opens and off in every exit path, faults included.
- **Requests cannot pick arbitrary devices.** A capture request may name `synthetic`, a device index, a stream URL, `csi://`, `sim://` or a clip in `RECORDINGS_DIR`. `gst://` pipelines and custom drivers are accepted only from server configuration.

## 5. Adding a new kind of hardware

Write one driver and register it. Nothing else changes.

```python
# e.g. ai_engine/hardware/drivers/thermal_cam.py
import numpy as np
from ai_engine.hardware import CaptureDevice, DeviceInfo, register_driver


class ThermalCamDevice(CaptureDevice):
    name = "thermal"

    def __init__(self, uri: str):
        self.uri = uri
        self._dev = None

    def open(self) -> bool:            # never raise; return False on failure
        ...

    def read(self):                    # (True, BGR uint8 HxWx3) or (False, None)
        ...

    def close(self) -> None:           # idempotent
        ...

    @property
    def is_open(self) -> bool:
        return self._dev is not None

    def info(self) -> DeviceInfo:
        return DeviceInfo(driver=self.name, uri=self.uri, live=True)


register_driver("thermal", lambda uri, w, h, fps: ThermalCamDevice(uri))
```

Import the module once at startup (for example from `ai_engine/hardware/__init__.py`), then set `CAMERA_URI=thermal://…`. Add the driver to the `DRIVERS` list in `ai_engine/tests/test_hal_contract.py`; it must pass the same contract as the built-in drivers.

## 6. What is not covered yet

- Presentation-attack detection (photos, screens). See `HARDWARE_READINESS.md` §4.
- Measured accuracy and timing on the chosen device. They need the device and a consented dataset.
- Multi-camera rooms: one source per classroom today.
