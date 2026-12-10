# RIT-Sync Vision — System Architecture & Cross-Module Contracts

**Document Version:** 2.0 (hardware-ready software release)  
**Authors:** Paul Bryton Raj (AI & System Lead), Pon Vijayalakshmi (Backend Lead), Rakesh Anand (Frontend Lead)  
**Status:** Approved Working Baseline  

---

## 1. Architectural Model

RIT-Sync Vision is designed as a **modular monolith** in a single monorepo:

```
rit-sync-vision/
├── frontend/       # Rakesh: React + TypeScript + Tailwind CSS UI
├── backend/        # Vijayalakshmi: FastAPI application, SQLite/PostgreSQL, sync queue
├── ai_engine/      # Paul: Python computer vision & recognition engine
├── shared/         # Agreed contracts (constants, schemas)
├── storage/        # Local data (database, encrypted templates, temp files)
└── docs/           # Specifications & evaluation reports
```

### Monolithic Runtime Integration (Phase 1)
```
[React Browser UI] 
       │
       │ HTTP / JSON API (/api/v1/...)
       ▼
[FastAPI Backend]
       ├── Auth, Users, Students, Sessions, Audit, Sync Queue
       ├── Local Database (SQLite)
       └── Calls internal ai_engine via Python API
               │
               ▼
       [AI Engine Package]
               ├── Camera Adapter (bounded window, faults, teacher stop)
               │      └── Hardware Abstraction Layer: CaptureDevice + IndicatorDevice
               │             (USB, RTSP/IP, CSI via GStreamer, file, synthetic, simulator)
               ├── Face Detection (YuNet) & Quality Gate
               ├── Face Tracklets (Multi-Frame)
               ├── Open-Set 1:N Recognition (SFace)
               └── Attendance Decision Engine
```

---

## 2. Fundamental Operating Principles

1. **Teacher Authority:**  
   The AI proposes attendance candidates; the teacher explicitly confirms and finalizes every attendance record.
2. **`NOT OBSERVED ≠ ABSENT`:**  
   If a student is not observed by the camera, the system marks them as `NOT_OBSERVED`. The system will **never** automatically infer `ABSENT`.
3. **Open-Set Identification:**  
   The camera will see non-registered individuals. The engine supports an explicit `UNKNOWN` state and will never force a nearest-match registered identity.
4. **Privacy by Default:**  
   Raw classroom video frames are processed in-memory and immediately discarded. No raw camera frames are stored on disk, sent over the network, or saved in audit logs.
5. **Multi-Frame Evidence:**  
   Decisions require multi-frame tracking and evidence accumulation; a single momentary frame cannot unilaterally declare identity.

---

## 3. End-to-End Attendance Flow

1. An admin registers students; a teacher or admin enrolls a face from consented photos. Only an AES-GCM encrypted template is stored (`face_templates`).
2. The teacher starts a session (`POST /api/v1/sessions/`) and receives a signed capture permit.
3. The teacher starts a capture (`POST /api/v1/sessions/{id}/capture`) with that permit. The backend validates the permit, picks the camera through the HAL and runs the AI pipeline in a worker thread (one capture per device).
4. The pipeline yields candidates: `PRESENT_CANDIDATE`, `NEEDS_REVIEW` or `NOT_OBSERVED`. The backend stores the first two as unfinalized records. A camera fault (`CAMERA_DISCONNECTED`, `CAMERA_FROZEN`) ends the run as `FAILED` and downgrades candidates to `NEEDS_REVIEW`.
5. The teacher reviews and finalizes `PRESENT` or `ABSENT`. Corrections need a reason. Everything is audit-logged.
6. On an edge device, each decision also goes to the outbox and is delivered to the central server when it is reachable.

## 4. Hardware Abstraction Layer

`ai_engine/hardware` is the only code that touches cameras and indicator lights. One source string (`CAMERA_URI`, a classroom's camera URL, or an allow-listed request value) selects the driver; new hardware registers a driver. Every driver passes the same contract tests. Details: `docs/HARDWARE_INTEGRATION_GUIDE.md`.

## 5. Deployment Modes

| `RUN_MODE` | Role |
|---|---|
| `standalone` | Laptop: everything local (Phase 1) |
| `edge` | Classroom device: capture, AI, local DB, outbox sync to the server |
| `server` | Central records; refuses captures |

Details: `docs/EDGE_DEPLOYMENT.md`. Security controls and the production checklist: `docs/SECURITY.md`.

## 6. Data Owned by the Backend

| Table | Purpose |
|---|---|
| `users`, `students`, `classrooms`, `subjects` | Master data |
| `capture_sessions`, `capture_permits` | Sessions and hashed permits (raw tokens never stored) |
| `attendance_records` | Candidates and teacher decisions |
| `face_templates` | Encrypted templates, revocable |
| `audit_logs` | Who did what (no images, tokens or passwords) |
| `sync_events` | Server side: received edge decisions (idempotent) |
| `edge_outbox` | Edge side: decisions waiting for delivery |

The schema is versioned with Alembic (`backend/migrations`).
