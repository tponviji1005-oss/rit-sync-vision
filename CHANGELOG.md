# Changelog

## v1.0-software: hardware-ready software release (2026-12)

Delivered as eight stacked pull requests, one per phase. Merge them in order.

### Phase 0: Baseline
- Fixed a committed merge conflict in `backend/app/main.py` and page file-name casing that broke the Linux build.
- Fixed backend tests (in-memory SQLite shared connection, tables created on first use, SQLAlchemy 2 raw SQL).
- Added the Dockerfiles `docker-compose.yml` referenced, GitHub Actions CI and a `slow` test marker.

### Phase 1: Critical fixes
- First admin on a fresh install (`FIRST_ADMIN_*` or `scripts/create_admin.py`).
- `/api/v1/ai/*` require login; captures require a valid permit for the caller's own session.
- YuNet is now downloaded (it was never in the repo, so every install silently used the weakest fallback detector).
- Real AI status instead of `NOT_IMPLEMENTED`.

### Phase 2: End-to-end attendance loop
- Face registration with encrypted templates and revocation.
- Background AI capture per session with status and stop; results stored as candidates.
- Audit log; reports (session CSV, student summary).

### Phase 3: Frontend wiring
- Every page uses the real API: login, classrooms and subjects, students, face registration, live capture, review and finalization, records, reports, system status, settings.
- Browser smoke test of the full teacher flow.

### Phase 4: Hardware Abstraction Layer
- `CaptureDevice` / `IndicatorDevice` interfaces and drivers: USB, RTSP/HTTP, CSI (Pi, Jetson) via GStreamer, file, synthetic, fault simulator; capture light (GPIO, sysfs, log).
- Dropped-frame tolerance, frozen-sensor detection (`CAMERA_FROZEN`), one contract test suite for every driver.
- `docs/HARDWARE_INTEGRATION_GUIDE.md`.

### Phase 5: Edge readiness
- `RUN_MODE` standalone / edge / server; offline outbox with idempotent sync, backoff and conflict reporting.
- Edge Docker Compose, amd64 + arm64 images, `scripts/benchmark_edge.py`, `docs/EDGE_DEPLOYMENT.md`.

### Phase 6: Security and privacy
- Production refuses unsafe config; Alembic migrations; login throttling; security headers; 8 h tokens.
- Template key honoured from `.env`; presentation-attack exposure harness; privacy audit in CI; `docs/SECURITY.md`.

### Phase 7: Docs, demo and release
- `python scripts/run_demo.py` one-command demo (`--check` drives the teacher flow in Chromium; runs in CI).
- README, architecture, API docs and integration report updated for the hardware-ready release.

### Known limitations
- Recognition accuracy and presentation-attack exposure are not yet measured on consented real data.
- Not yet run on target classroom hardware (Pi, Jetson, IP camera).
- The roster is every active student; there is no class membership in the data model yet.
