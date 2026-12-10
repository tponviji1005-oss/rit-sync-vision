# RIT-Sync Vision: Edge Deployment

**Status:** software ready for a classroom device; not yet run on target hardware.

## 1. Three ways to run the same code

| `RUN_MODE` | Where | Camera and AI | Database | Sync |
|---|---|---|---|---|
| `standalone` (default) | Teacher laptop, Phase 1 | Yes | Local SQLite | None |
| `edge` | Classroom device (Raspberry Pi 5, Jetson, mini PC) | Yes | Local SQLite | Outbox → central server |
| `server` | Institution server | No (captures return `409`) | Central database | Receives from devices |

```text
 Classroom 101 (edge)                 Classroom 102 (edge)
 camera → AI → local DB → outbox      camera → AI → local DB → outbox
                    \                         /
                     └── HTTPS, idempotent ──┘
                              ▼
                    Central server (server mode)
                    all sessions and finalized records
```

The edge device keeps working with no network: teachers run captures, review and finalize locally. Decisions reach the server when the link is back.

## 2. How a decision gets to the server

1. A teacher finalizes, corrects or manually enters a record on the edge device. In the same database, the decision is written to the `edge_outbox` table (`PENDING`). The first decision of a session also queues the session's registration.
2. Every `SYNC_INTERVAL_SECONDS` (default 30), the sync client:
   - logs in to `SYNC_SERVER_URL` as `SYNC_USERNAME`;
   - registers each new session with `POST /api/v1/sync/sessions` (matched by room number, subject code and teacher username; stored on the server as `COMPLETED`);
   - pushes decisions with `POST /api/v1/sync/attendance` in batches of `SYNC_BATCH_SIZE`.
3. Server answers:

   | Server says | Outbox becomes | Meaning |
   |---|---|---|
   | `SYNCED` or `DUPLICATE` | `SYNCED` | Stored, or already stored (a replay is harmless) |
   | `CONFLICT` | `CONFLICT` | The server already has a different teacher-finalized value. Nothing is overwritten; a person decides |
   | `REJECTED` | `REJECTED` | For example an unknown student code on the server; a person fixes the data |
   | no answer, 5xx, network error | stays `PENDING` | Retried with backoff: 30 s, 60 s, 120 s … up to 1 h |

Every event has a stable `event_id` (`<DEVICE_ID>:<uuid>`), so delivery is at-least-once and never creates duplicates (MANAGE.md §7). Only teacher decisions (`PRESENT`/`ABSENT`) are synced: never frames, images, embeddings or permit tokens.

Status: System Status in the web app (row "Deployment · edge"), or `GET /api/v1/edge/sync-status`. An admin can force a delivery with `POST /api/v1/edge/sync-now`.

## 3. Setting up a classroom device

1. On the central server: `RUN_MODE=server`, create the classrooms, subjects, students and teacher accounts, and an **admin** account for devices to sync with (for example `edge-sync`). Room numbers, subject codes, student IDs and teacher usernames must match the edge devices.
2. On the device, copy `.env.example` to `.env` and set:
   ```bash
   RUN_MODE=edge
   DEVICE_ID=room-101
   SYNC_SERVER_URL=https://attendance.example.edu
   SYNC_USERNAME=edge-sync
   SYNC_PASSWORD=<from your secret store>
   CAMERA_URI=0                      # or rtsp://…, csi://0?platform=pi
   CAPTURE_INDICATOR=gpio:17
   SECRET_KEY=<random>
   TEMPLATE_ENCRYPTION_KEY=<random>
   ```
3. Start it: `docker compose -f docker-compose.edge.yml up -d --build`. The images build for `linux/amd64` and `linux/arm64` (`.github/workflows/images.yml`).
4. Download the models once: `python scripts/download_models.py`.
5. Measure: `python scripts/benchmark_edge.py --json room-101.json`, then fill in the table below.

## 4. Benchmarks

`scripts/benchmark_edge.py`, models YuNet 2023mar + SFace 2021dec, 1280×720 frames, public-domain sample face.

| Device | Model load | 1 face | 4 faces | 9 faces | 30 s window (4 faces) | Peak memory |
|---|---|---|---|---|---|---|
| Cloud container, 4 vCPU x86_64 (development reference) | 99 ms | 18 ms/frame | 45 ms/frame | 77 ms/frame | 22.0 s (1.37× real time) | 287 MB |
| Raspberry Pi 5 | not measured | | | | | |
| Jetson Orin Nano | not measured | | | | | |

A device keeps up with live capture when its 30 s window finishes in 30 s or less, at the number of faces its room has.

## 5. Not covered yet

- Pushing roster changes (students, enrollment) from the server to devices. Today each device is set up with the same data.
- Device fleet management and remote updates.
- Mutual TLS or per-device keys. Devices use a normal account over HTTPS.
