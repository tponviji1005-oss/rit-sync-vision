# RIT-Sync Vision: Phase 2 Hardware Readiness & Security Test Plan

**Author:** Paul Bryton Raj (AI & System Lead)
**Version:** 1.0 (2026-11-18)

This document prepares the move from the Phase 1 laptop webcam to a dedicated classroom device (PRD §7.2, §19). Nothing here selects hardware. Selection follows the measurements below.

---

## 1. Camera replacement path

The camera is reached only through the Hardware Abstraction Layer (`ai_engine/hardware`). A classroom camera is integrated by configuration (`CAMERA_URI`, or a camera URL per classroom), or by registering one new `CaptureDevice` driver. USB, RTSP/IP, CSI (Raspberry Pi, Jetson), recorded-file, synthetic and fault-simulator drivers already exist, and every driver must pass `ai_engine/tests/test_hal_contract.py`. The full procedure is in `docs/HARDWARE_INTEGRATION_GUIDE.md`.

The requirements below are enforced by the HAL and the camera adapter:

- A read failure that persists, or a device that will not open, sets `fault = ReasonCode.CAMERA_DISCONNECTED`; a frozen sensor sets `CAMERA_FROZEN`. A capture never ends silently.
- The capture indicator (FR-006/FR-103) is an `IndicatorDevice` (`CAPTURE_INDICATOR=gpio:<pin>` on a Pi), switched on after the device opens and off on every exit path.
- Frames stay in memory only. No driver records or buffers to disk.
- Resolution and status are reported by `CaptureDevice.health()` and shown in System Status.

## 2. Camera geometry checklist (validation stages A/B)

- Measure the room: rows, seat positions, camera mounting height and angle.
- For each seat zone, record the face height in pixels at the chosen resolution and lens. The quality gate rejects faces under 48 px, so aim for 80 px or more at the back row.
- Run `scripts/evaluate_ai.py --data <zone clips>` per zone and report the **usable-track share** per zone. The target is 95% or more.
- Record occlusion and the lighting variation across the day.
- Treat a zone below target as a documented limitation with a manual fallback. It is never grounds for inferring absence.

## 3. Edge compute benchmark checklist

Run `python scripts/benchmark_edge.py --json <device>.json` on each candidate device and add the numbers to `docs/EDGE_DEPLOYMENT.md` §4. It covers model load, ms/frame at 1/4/9 faces, a 30 s window and peak memory. Thermal, power and real-clip measurements stay manual.

For each candidate device, using the same recorded clips:

| Measure | How |
|---|---|
| Model load time | time `AIEnginePipeline()` construction |
| ms/frame, faces/frame 1, 10, 30 | `evaluate_ai.py` video section |
| Total processing time for a 30 s and a 120 s window | `processing_time_ms` |
| Peak memory | OS tools during a 120 s session |
| Thermal and power | sustained 10-session run |
| Offline queue reliability | `backend/tests/test_edge_sync.py` (outage, backoff, replay, conflict); repeat with the real network |

## 4. Presentation attack (PAD) test plan

Following the ISO/IEC 30107-3 approach, report results per attack type and never as a blanket claim. The harness is ready: `python scripts/pad_evaluation.py --data <consented set>` (layout in `ai_engine/evaluation/pad.py`) reports APCER per attack type and BPCER for bona fide presentations. The current software has **no PAD**. It will match a sufficiently good printed photo or screen replay of an enrolled student.

| Attack | Procedure | Expected today | Metric |
|---|---|---|---|
| Printed photo (A4, colour) | hold in front of camera for the window | likely `PRESENT_CANDIDATE` | APCER per attack type |
| Phone/tablet screen photo | same | likely matched | APCER |
| Video replay on screen | play recorded clip | likely matched | APCER |
| Poor-quality input | blur, dark, far | `INSUFFICIENT_QUALITY` / `NOT_OBSERVED` | rejection rate |
| Tampered metadata | altered permit/session fields | `PERMIT_INVALID` / `PERMIT_EXPIRED` (needs backend verifier) | rejection rate |
| Unauthorized camera access | start session without permit | camera never opened | pass/fail |
| Unauthorized template access | read stored templates without key | AES-GCM ciphertext only | pass/fail |

Mitigations to evaluate in Phase 2:

- Multi-frame liveness cues (blink, head motion across a track).
- IR or depth sensing on the classroom device.
- Teacher review of `PRESENT_CANDIDATE` lists, which remains the final control.

## 5. Security limitations (current)

- A signed permit proves authorization, not genuine live capture or physical presence.
- The development template key is public. Production must set `TEMPLATE_ENCRYPTION_KEY` (the backend refuses to start without it when `APP_ENV=production`) and should use a hardware key store (TPM) in Phase 2.
- Clock checks on the AI side only catch an obviously wrong clock. Rollback protection with counters and permit expiry belongs to the backend and device design.
- Embeddings are biometric data, even though raw frames are never stored. Protect and revoke them like templates.
