<div align="center">

# RIT-Sync Vision

### Attendance that takes care of itself, with the teacher still in charge.

A classroom camera proposes attendance from a short 30–120 second capture.
The teacher reviews it and finalizes it.
Nobody is ever marked absent by a machine.

![Status](https://img.shields.io/badge/release-v1.0--software-cd202c)
![Tests](https://img.shields.io/badge/tests-246%20passing-2ea44f)
![Hardware](https://img.shields.io/badge/hardware-ready%20to%20integrate-blue)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab)
![React](https://img.shields.io/badge/React-19-61dafb)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)

[**Try the demo**](#-try-it-in-one-command) · [**How it works**](#-how-it-works) · [**Hardware ready**](#-built-to-move-onto-hardware) · [**Proof**](#-proof-not-promises) · [**Roadmap**](#-roadmap) · [**Docs**](#-documentation)

</div>

---

## 📌 The problem

Taking attendance by hand costs teaching time in every class, every day. Proxy answers slip through, and records are kept in registers or spreadsheets that are hard to report on.

Fully automatic face-recognition systems promise to fix this, but they bring new problems:

- 🎯 **They decide on their own.** A wrong match marks a student present who was not there, or absent who was.
- 👁️ **"Not seen" becomes "absent".** A student hidden behind a classmate is punished for the camera's blind spot.
- 🔒 **They hoard footage and faces**, with weak controls over who can see them.
- 🧱 **They lock you into one box of hardware**, so the software cannot move to a better camera.

## 💡 The solution

**RIT-Sync Vision is an attendance assistant, not an attendance judge.**

<table>
<tr>
<td width="33%" align="center"><h3>1 · Capture</h3>The teacher starts an authorized 30–120 second capture. The camera only opens with a signed, time-limited permit.</td>
<td width="33%" align="center"><h3>2 · Propose</h3>The AI detects, tracks and recognizes faces across many frames, and proposes <b>Present candidate</b>, <b>Needs review</b> or <b>Not observed</b> for each student.</td>
<td width="33%" align="center"><h3>3 · Decide</h3>The teacher reviews the list and finalizes <b>Present</b> or <b>Absent</b>. Every decision and correction is audited.</td>
</tr>
</table>

> **Not observed is never absent.** Only a teacher's decision makes a record ABSENT.

---

## 🧭 How it works

```mermaid
flowchart LR
    T([Teacher]) -->|starts session| P[Signed capture permit]
    P --> C[Camera via<br/>Hardware Abstraction Layer]
    C -->|frames, in memory only| D[Detect faces<br/>YuNet]
    D --> Q{Quality gate<br/>size · blur · light}
    Q -->|usable| TR[Track across frames]
    TR --> R[Recognize<br/>SFace, open-set]
    R --> E[Decision engine<br/>multi-frame evidence]
    E --> PC[Present candidate]
    E --> NR[Needs review]
    E --> NO[Not observed]
    PC & NR & NO --> RV([Teacher review])
    RV -->|finalize| F[(Present / Absent<br/>+ audit log)]
```

| Stage | What happens | Why it matters |
|---|---|---|
| **Permit** | The session issues a signed, expiring capture permit; the backend checks it before any camera opens | No unauthorized recording |
| **Detect** | YuNet finds every face and its landmarks in each frame | Works on full classrooms, not one face at a time |
| **Quality gate** | Tiny, blurred or dark faces are set aside with a reason code | Weak evidence is never used for identity |
| **Track** | Faces are linked across frames into tracks | One glance is never proof; evidence accumulates |
| **Recognize** | SFace embeddings are compared against encrypted templates, with a threshold and a best-vs-second-best margin | Strangers stay **UNKNOWN**; close calls go to review |
| **Decide** | Tracks become one candidate per student; duplicates and identity switches are flagged | No double counting, no silent conflicts |
| **Review** | The teacher finalizes; corrections need a written reason | People stay accountable for the record |

---

## 🛡️ Principles we will not trade away

| Principle | What the software actually enforces |
|---|---|
| **Teacher authority** | The AI writes only *candidates*. Finalization is a teacher action. AI runs and offline sync never overwrite a finalized record |
| **Not observed ≠ absent** | Unseen students stay `NOT_OBSERVED` (neutral grey in the UI) until a teacher decides |
| **No permit, no camera** | Captures need a valid permit for that session and that teacher; one capture per device at a time |
| **Frames never leave memory** | Frames are released after each frame and never stored, logged or synced. CI fails if media appears where it must not |
| **Templates are protected** | Only AES-256-GCM ciphertext of face templates is stored. Enrollment photos are never saved. Revocation wipes the template |
| **Open-set by design** | Visitors and unenrolled people are `UNKNOWN`, never forced onto the nearest student |
| **Honest limits** | No anti-spoofing claims. Accuracy is reported only when measured (see [Proof](#-proof-not-promises)) |

---

## 🖥️ Product tour

A full web app for teachers and administrators, built with React and Tailwind CSS.

| Page | What you do there |
|---|---|
| **Dashboard** | Active students, face enrollment count, today's sessions, AI engine health, recent sessions |
| **Classes** | Classrooms (with their camera) and subjects |
| **Students** | The roster and each student's enrollment status |
| **Face Registration** | Enroll from 1–5 consented photos (a consent checkbox is required), see status, revoke |
| **Live Capture** | Start a session, pick the camera and window, watch the AI stages progress, stop at any time |
| **Attendance Review** | See each AI proposal and its confidence, decide Present or Absent, finalize, correct with a reason |
| **Attendance Records** | Session history, CSV export, each student's history |
| **Reports** | Session CSV, student summaries (teacher-finalized records only), audit log for admins |
| **System Status** | Live health of the API, AI engine, detector, recognizer, capture device, sync and deployment mode |
| **Settings · Profile** | Account management for admins, your own profile |

Every page has loading, empty, error, offline and permission-denied states, and every state is wired to the real API.

---

## 🔌 Built to move onto hardware

RIT-Sync Vision was planned as a hardware product. It ships first as software, **engineered so the move to classroom hardware is a configuration change, not a rewrite.**

### The Hardware Abstraction Layer

```mermaid
flowchart TB
    APP[Web app · Backend · AI pipeline] --> ADP[Camera adapter<br/>window · faults · teacher stop]
    ADP --> HAL{{Hardware Abstraction Layer}}
    HAL --> U[USB webcam<br/><i>laptop today</i>]
    HAL --> I[RTSP / IP camera<br/><i>classroom</i>]
    HAL --> CS[CSI camera<br/><i>Raspberry Pi · Jetson</i>]
    HAL --> V[Video file<br/><i>tests · demos</i>]
    HAL --> S[Simulator<br/><i>fault injection</i>]
    HAL --> L[Capture light<br/><i>GPIO · sysfs</i>]
```

Nothing above the HAL opens a camera. One setting picks the device:

| `CAMERA_URI` | Device |
|---|---|
| `0` | Laptop or USB webcam |
| `rtsp://user:pass@10.0.5.21/stream1` | IP camera or NVR channel (credentials are always redacted) |
| `csi://0?platform=pi` · `csi://0?platform=jetson` | Camera module on a Raspberry Pi or Jetson |
| `sim://?disconnect_after=40` | Simulated hardware fault, for testing |

**Hardware-grade behaviour, already built in:**

- 🔦 The **capture light** turns on when the camera opens and off on every exit, faults included (`CAPTURE_INDICATOR=gpio:17`).
- 📶 **A flaky link is tolerated:** a single dropped frame is skipped, and only repeated failures count as a disconnect.
- 🧊 **A frozen sensor is detected:** identical frames for 10 s end the run with `CAMERA_FROZEN`.
- 🚨 **A fault is never a silent success:** the run is marked `FAILED`, and every candidate is downgraded to *Needs review*.
- 🧩 **New hardware is one file:** implement `CaptureDevice`, call `register_driver()`, and pass the shared contract tests.

### One codebase, three deployments

```mermaid
flowchart LR
    subgraph R1[Classroom 101 · edge]
      A1[Camera → AI → local DB] --> O1[(Outbox)]
    end
    subgraph R2[Classroom 102 · edge]
      A2[Camera → AI → local DB] --> O2[(Outbox)]
    end
    O1 -- HTTPS · idempotent · retries --> S[(Central server)]
    O2 -- HTTPS · idempotent · retries --> S
```

| `RUN_MODE` | Where | What it does |
|---|---|---|
| `standalone` | Teacher's laptop | Everything local: today's Phase 1 setup |
| `edge` | Classroom device | Captures and works fully **offline**; teacher decisions sync when the network is back |
| `server` | Institution server | Central records from every classroom; no cameras |

Offline sync is built for the real world. Every decision has a stable ID, so replays create no duplicates. Outages back off from 30 s up to 1 h. Conflicts are shown to a person instead of being overwritten. Container images build for **amd64 and arm64**.

---

## 🧱 Under the hood

| Layer | Technology |
|---|---|
| **Web app** | React 19, TypeScript, Tailwind CSS 4, Vite |
| **API** | FastAPI, Pydantic 2, SQLAlchemy 2, Alembic migrations, JWT auth |
| **Database** | SQLite on laptops and edge devices; any SQLAlchemy database for the central server |
| **Face detection** | OpenCV **YuNet** 2023mar, MIT licence (~230 KB, CPU-friendly, gives landmarks) |
| **Face recognition** | OpenCV **SFace** 2021dec, Apache-2.0 licence (128-d embeddings, landmark-aligned) |
| **Template security** | AES-256-GCM via `cryptography` |
| **Hardware** | Own HAL over OpenCV, FFmpeg (RTSP) and GStreamer (CSI) |
| **Quality** | pytest (246 tests), ESLint, Playwright browser test, GitHub Actions CI |
| **Packaging** | Docker, Docker Compose (laptop and edge), multi-arch images |

All model weights have permissive licences and are downloaded with checksum verification (`scripts/download_models.py`).

---

## 📊 Proof, not promises

**What is verified today**

| Check | Result |
|---|---|
| Automated tests (backend + AI engine) | **246 passing** |
| Full teacher flow in a real browser | **Passing in CI on every pull request**: enroll a face → capture → review → finalize |
| One-command demo from a clean clone | **Passing**: about 11 s once models are cached |
| HAL contract suite | **38 tests**: every driver, every fault path |
| Edge ↔ server sync | Tested across two processes: outage, backoff, delivery, replay, conflict |
| Privacy audit | Passing in CI: no frames, faces, weights or secrets where they must not be |

**Performance on a development reference machine**

4 vCPU x86_64 cloud container, 1280×720 frames, YuNet + SFace (`python scripts/benchmark_edge.py`):

| Model load | 1 face / frame | 4 faces / frame | 9 faces / frame | 30 s window, 4 faces | Peak memory |
|---|---|---|---|---|---|
| 99 ms | 18 ms | 45 ms | 77 ms | 22.0 s (1.37× real time) | 287 MB |

**What is not measured yet. We say so plainly:**

| Open item | How it will be measured |
|---|---|
| Recognition accuracy (false match / false non-match rates) | `scripts/evaluate_ai.py` on a consented dataset |
| Presentation attacks (printed photo, screen replay) | `scripts/pad_evaluation.py`, per attack type. Today there is no anti-spoofing; teacher review is the control |
| Speed on the target device | `scripts/benchmark_edge.py` on the chosen Pi, Jetson or mini PC |
| Seat-zone coverage in a real room | The camera geometry checklist in `docs/HARDWARE_READINESS.md` |

---

## 🗺️ Roadmap

```mermaid
timeline
    title From software to classroom hardware
    Phase 1 · Software (done) : End-to-end web app, API and AI pipeline
                              : Hardware Abstraction Layer and simulator
                              : Edge mode with offline sync
                              : Security hardening and CI
    Phase 2 · Measure : Consented accuracy evaluation
                      : Presentation-attack exposure
                      : Device benchmarks (Pi 5, Jetson, IP camera)
    Phase 3 · Pilot : One classroom, shadow mode beside manual roll call
                    : Camera placement per seat zone
                    : Institutional privacy approval
    Phase 4 · Scale : Multi-room central server
                    : Roster sync to devices, fleet updates
                    : Liveness cues or IR/depth sensing
```

---

## 🚀 Try it in one command

```bash
pip install -r requirements.txt scikit-image
python scripts/run_demo.py
```

The script downloads the models, starts the API and the web app, and loads demo data: a teacher, a classroom, two students (one enrolled from a public-domain sample face) and a demo clip. Then open **http://localhost:5173**.

| Sign in as | Username | Password |
|---|---|---|
| Teacher | `teacher1` | `TeacherPass123!` |
| Administrator | `admin` | `AdminPass123!` |
| Demo presenter | `demo` | `DemoPass123!` |

**Try this:** **Live Capture** → LH-101 + CS301 → **Start session** → camera *Other…* = `demo-class.avi` (or your webcam) → **Start capture** → **Review attendance** → **Finalize**.

### 🎥 Live demo on your laptop camera

Click **Try the demo** on the sign-in page (no password needed), or sign in as **demo**, for the separate Demo dashboard, built for showing on a projector. It is not the teacher app, and teachers never see it.

1. **Turn on camera** (the browser asks once; it works on `localhost` or HTTPS).
2. Type a name, tick consent, **Take 3 snapshots and enroll**.
3. **Start capture**: every face gets a live box. Green means recognized, blue means still collecting evidence, grey means unknown, and red means rejected by the quality gate. Counters show faces, recognized and unknown people, quality rejections, frames per second and milliseconds per frame.
4. When the window ends (or **Stop early**), review the proposals and **Finalize**, exactly as a teacher does.

The demo runs the full real pipeline: a signed permit, YuNet + SFace, multi-frame decisions, teacher-style finalize and the audit log. Frames are analyzed in memory and never stored. The browser camera is just one more driver in the Hardware Abstraction Layer (`browser://`), so the same code moves to classroom cameras unchanged. Demo people and the Demo classroom stay out of every teacher view. The demo needs `DEMO_MODE=true`, and the API refuses to start with it in production. With it off, the **Try the demo** button is hidden and its endpoint answers 404. One-click sign-in only ever opens a teacher-role demo account, never an admin.

`python scripts/run_demo.py --check` does all of that automatically in a headless browser, including the Demo dashboard with a fake camera.

### 🎤 Pitch mode: the real teacher app on your laptop

```bash
python scripts/run_pitch.py
```

The teacher portal opens on **http://localhost:5173** and the laptop camera demo on **http://localhost:5174** (click **Try the demo**). Both use the same API, and because they're on separate ports, each keeps its own sign-in, so you can have both open side by side. Use `--demo-port 0` for the teacher portal only.

Same easy sign-ins as above, but the real system: your laptop webcam is the camera, and the people you enroll are real. A permanent pitch database (`storage/database/pitch.db`) means anyone you enroll before the pitch is still there on stage. It starts with the LH-101 classroom and CS301 subject ready and no sample students, opens the browser, and checks sign-in, the AI models and the webcam before you begin.

1. **admin** → **Students**: add each person → **Face Registration**: upload one to five clear face photos of them (the Windows Camera app or a phone works). Do this before the pitch.
2. **teacher1** → **Live Capture**: LH-101 + CS301 → **Start session** → webcam → **Start capture**.
3. **Review attendance** → **Finalize** → **Reports**.

`--reset` starts over with an empty pitch database (the old one is kept as a backup), `--check` runs the start-up checks and stops, and `--api-port` / `--ui-port` pick other ports if 8000/5173 are busy. Its private keys are made once, kept beside the database and never committed. The sign-ins are well known, so pitch mode is for your laptop, not for production.

<details>
<summary><b>Manual setup</b></summary>

```bash
cp .env.example .env
pip install -r requirements.txt
python scripts/download_models.py                                   # YuNet + SFace
python scripts/create_admin.py --username admin --email admin@example.edu
uvicorn backend.app.main:app --reload                               # API on :8000, docs at /docs

cd frontend && npm ci && npm run dev                                # web app on :5173
```

Requirements: Python 3.12+, Node.js 22.
</details>

<details>
<summary><b>Docker, edge device and production</b></summary>

```bash
docker compose up --build                                  # laptop: API + web app
docker compose -f docker-compose.edge.yml up -d --build    # classroom edge device (amd64 / arm64)
alembic upgrade head                                        # production database migrations
```

With `APP_ENV=production`, the API refuses to start unless the secret key, CORS origins, debug mode and template encryption key are all set safely. See `docs/SECURITY.md`.
</details>

<details>
<summary><b>Running the checks</b></summary>

```bash
python -m pytest                        # 246 backend + AI tests
cd frontend && npm run lint && npm run build
python scripts/run_demo.py --check      # full stack in Chromium
python scripts/privacy_audit.py         # privacy guard
```
</details>

---

## 🗂️ Repository map

```text
rit-sync-vision/
├── frontend/            React web app: pages, typed API client, auth
├── backend/
│   ├── app/modules/     auth · users · students · classrooms · subjects · sessions
│   │                    attendance · face_registration · camera · reports
│   │                    audit_logs · synchronization · edge_sync · ai_processing
│   ├── migrations/      Alembic schema history
│   └── tests/           API, security, end-to-end and edge-sync tests
├── ai_engine/
│   ├── hardware/        Hardware Abstraction Layer: interfaces, registry, drivers
│   ├── detection/ · quality_check/ · tracking/ · recognition/ · decision_engine/
│   ├── privacy/         frame lifecycle, template encryption, privacy auditor
│   ├── evaluation/      presentation-attack harness
│   └── tests/           pipeline, HAL contract and PAD tests
├── shared/              contracts shared by backend and AI (schemas, reason codes)
├── scripts/             demo, models, admin, benchmark, evaluation, privacy audit
├── docs/                architecture, API, hardware, edge, security
├── recordings/          authorized input clips (never committed)
└── storage/             local database and encrypted templates (never committed)
```

## 📚 Documentation

| Read this | To learn |
|---|---|
| [`docs/SYSTEM_ARCHITECTURE.md`](docs/SYSTEM_ARCHITECTURE.md) | Modules, data, end-to-end flow, deployment modes |
| [`docs/API_DOCUMENTATION.md`](docs/API_DOCUMENTATION.md) | Every endpoint, with auth and errors |
| [`docs/HARDWARE_INTEGRATION_GUIDE.md`](docs/HARDWARE_INTEGRATION_GUIDE.md) | Connecting cameras and lights, adding a driver |
| [`docs/EDGE_DEPLOYMENT.md`](docs/EDGE_DEPLOYMENT.md) | Classroom devices, offline sync, benchmarks |
| [`docs/HARDWARE_READINESS.md`](docs/HARDWARE_READINESS.md) | Phase 2 measurement and attack test plan |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Production checklist, controls, known limits |
| [`docs/AI_WORKFLOW.md`](docs/AI_WORKFLOW.md) · [`docs/AI_MODEL_EVALUATION.md`](docs/AI_MODEL_EVALUATION.md) | The AI pipeline and how it is evaluated |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed in v1.0-software |
| [`MANAGE.md`](MANAGE.md) | How the team works |

---

## 👥 Team

| | Member | Owns |
|---|---|---|
| 🎨 | **Rakesh Anand** | Frontend: the teacher and admin web app |
| 🗄️ | **Pon Vijayalakshmi** | Backend: API, data, sessions, sync |
| 🧠 | **Paul Bryton Raj** | AI engine, hardware abstraction, system integration |

---

<div align="center">

**Responsible use.** Use RIT-Sync Vision only with informed consent, a non-biometric alternative for anyone who opts out, and institutional privacy approval before any real classroom pilot. The demo uses public-domain sample data only.

<sub>AI proposes · Teachers decide · Not observed is never absent</sub>

</div>
