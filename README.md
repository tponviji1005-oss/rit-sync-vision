# RIT-Sync Vision

**Classroom attendance assistant: a camera proposes, the teacher decides.**

RIT-Sync Vision watches an authorized classroom camera for a bounded window (30–120 s), detects and tracks faces, matches them against encrypted templates of consenting students, and proposes attendance candidates. The teacher reviews every record and finalizes it. A student the camera did not see is marked **Not observed**, never automatically absent.

The project was planned as a hardware product and delivered first as **software that is ready to move onto classroom hardware**. Today it runs on a laptop webcam. A Hardware Abstraction Layer means that switching to an IP camera, a Raspberry Pi or a Jetson board is a configuration change. The same code also runs as an offline edge device that syncs to a central server.

---

## Try it in one command

```bash
pip install -r requirements.txt scikit-image
python scripts/run_demo.py
```

The script downloads the face models, starts the backend and the web app, and loads demo data (a teacher, a classroom, two students, one enrolled with a public-domain sample face, and a demo clip). Then open http://localhost:5173:

| Account | Username | Password |
|---|---|---|
| Teacher | `teacher1` | `TeacherPass123!` |
| Administrator | `admin` | `AdminPass123!` |

As the teacher: **Live Capture** → LH-101 + CS301 → **Start session** → camera "Other…" = `demo-class.avi` (or your webcam) → **Start capture** → **Review attendance** → finalize.

`python scripts/run_demo.py --check` runs the same demo and then drives the whole teacher flow in Chromium. CI runs it on every pull request.

---

## Architecture

```text
 Teacher web app (React)          Login, classes, students, face registration,
          │ HTTP /api/v1           live capture, review & finalize, reports, system status
          ▼
 FastAPI backend                  Auth & roles, sessions + signed capture permits, attendance,
          │ Python call            audit log, reports, offline sync (edge outbox / central server)
          ▼
 AI engine                        Detect (YuNet) → quality gate → track → recognize (SFace,
          │ frames in memory       open-set UNKNOWN) → decide (never ABSENT) → candidates
          ▼
 Hardware Abstraction Layer       CaptureDevice + IndicatorDevice, chosen by CAMERA_URI
          ▼
 USB webcam · RTSP/IP camera · CSI camera (Pi, Jetson) · video file · simulator
```

| Deployment (`RUN_MODE`) | Where | What runs |
|---|---|---|
| `standalone` | Teacher laptop | Everything, local SQLite |
| `edge` | Classroom device | Camera + AI + local DB; finalized decisions sync to the server when online |
| `server` | Institution server | Central records; no cameras |

## Non-negotiable rules

- The AI proposes; **the teacher finalizes** every record.
- **Not observed ≠ absent.** Only a teacher decision makes a record ABSENT.
- **No permit, no camera.** Each capture needs a signed, unexpired permit for that session.
- **Frames never leave memory.** No footage or photos are stored, logged or synced. Face templates are AES-GCM encrypted and can be revoked.

---

## Manual setup

```bash
cp .env.example .env                    # adjust as needed
pip install -r requirements.txt
python scripts/download_models.py       # YuNet detector + SFace recognizer (checksum-verified)
python scripts/create_admin.py --username admin --email admin@example.edu
uvicorn backend.app.main:app --reload   # API on :8000, docs at /docs

cd frontend && npm ci && npm run dev    # web app on :5173 (proxies /api to :8000)
```

Docker: `docker compose up --build`. On an edge device: `docker compose -f docker-compose.edge.yml up -d --build` (amd64 and arm64).

### Database migrations
Development creates tables automatically. Production uses Alembic:
```bash
alembic upgrade head                          # apply migrations (DATABASE_URL from .env)
alembic revision --autogenerate -m "change"   # after changing a model
```

### Running tests
```bash
python -m pytest                       # backend + AI engine (~250 tests)
cd frontend && npm run lint && npm run build
python scripts/run_demo.py --check     # full stack in a browser
python scripts/privacy_audit.py        # no frames, faces, weights or secrets where they must not be
```

---

## Moving to hardware

| Step | Where |
|---|---|
| Choose the camera: `CAMERA_URI=0` (webcam), `rtsp://…` (IP camera), `csi://0?platform=pi\|jetson` | `docs/HARDWARE_INTEGRATION_GUIDE.md` |
| Capture light: `CAPTURE_INDICATOR=gpio:17` | same |
| Add a new kind of camera: one `CaptureDevice` driver + `register_driver()` | same, §5 |
| Prove the device: `ai_engine/tests/test_hal_contract.py` with the camera attached | same, §3 |
| Measure the device: `python scripts/benchmark_edge.py` | `docs/EDGE_DEPLOYMENT.md` §4 |
| Classroom geometry, PAD tests, evaluation | `docs/HARDWARE_READINESS.md` |

## Project status

| Area | Status |
|---|---|
| Teacher web app, backend API, AI pipeline | Working end to end; tested in CI and in a browser |
| Hardware Abstraction Layer | USB, RTSP, file, synthetic and simulator drivers tested; CSI driver ready, needs a GStreamer OpenCV on the device |
| Edge mode and sync | Tested across two processes (outage, backoff, replay, conflict) |
| Security | Production config checks, migrations, throttling, audit log, privacy audit in CI |
| Recognition accuracy | **Not measured yet.** Needs a consented dataset (`scripts/evaluate_ai.py`) |
| Presentation attacks | **No anti-spoofing.** Exposure is measurable (`scripts/pad_evaluation.py`); teacher review is the control |
| Classroom hardware | **Not yet run on a Pi, Jetson or IP camera.** Benchmarks exist for a cloud CPU only |

## Documentation

| Document | Contents |
|---|---|
| `docs/SYSTEM_ARCHITECTURE.md` | Modules, contracts, deployment modes |
| `docs/API_DOCUMENTATION.md` | Every endpoint |
| `docs/HARDWARE_INTEGRATION_GUIDE.md` | Connecting cameras and indicators, adding drivers |
| `docs/EDGE_DEPLOYMENT.md` | Edge devices, sync, benchmarks |
| `docs/HARDWARE_READINESS.md` | Phase 2 measurement and PAD test plan |
| `docs/SECURITY.md` | Production checklist, controls, limitations |
| `docs/AI_WORKFLOW.md`, `docs/AI_MODEL_EVALUATION.md` | AI pipeline and evaluation method |
| `docs/INTEGRATION_REPORT.md` | Deliverable status |
| `MANAGE.md` | Team rules and ownership |
| `CHANGELOG.md` | What changed in each release |

## Team

| Member | Area |
|---|---|
| Rakesh Anand | Frontend: React web app |
| Pon Vijayalakshmi | Backend: FastAPI, data, sync |
| Paul Bryton Raj | AI engine, hardware abstraction, system integration |
