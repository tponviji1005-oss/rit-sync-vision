# RIT-Sync Vision: Frontend

React 19 + TypeScript + Tailwind CSS teacher interface. Every page reads and writes the real
FastAPI backend; there is no sample data.

## Run

```bash
npm ci
npm run dev        # http://localhost:5173, proxies /api to http://localhost:8000
```

Start the backend first (see the root README). To point the dev proxy elsewhere, set
`VITE_PROXY_TARGET` (Docker Compose sets it to `http://backend:8000`). To call an API on another
origin without the proxy, set `VITE_API_BASE_URL` at build time.

The first login needs an admin account: set `FIRST_ADMIN_*` for the backend or run
`python scripts/create_admin.py`.

## Structure

| Path | Purpose |
|---|---|
| `src/services/api.ts` | fetch client: bearer token, JSON, typed `ApiError` (offline, 401, 403) |
| `src/services/endpoints.ts` | one typed function per backend endpoint |
| `src/services/types.ts` | response types mirroring the backend schemas |
| `src/auth/AuthContext.tsx` | login, logout, current user, session expiry |
| `src/hooks/useApi.ts` | load-on-mount data hook with reload |
| `src/components/ui/kit.tsx` | shared cards, buttons, status badges, loading/empty/error/offline states |
| `src/pages/` | one component per page |

## Pages

| Page | Backend |
|---|---|
| Dashboard | students, sessions, AI status |
| Classes | classrooms and subjects (admin edits) |
| Students | student roster (admin edits) |
| Face Registration | `POST/GET/DELETE /students/{id}/face`, consent checkbox required |
| Live Capture | start session, run/stop the AI capture, live status |
| Attendance Review | candidates, teacher decisions, finalize, audited corrections |
| Attendance Records | session list, CSV export, student history |
| Reports | session CSV, student summary, audit log (admin) |
| System Status | API, AI engine, detector, recognizer, camera pipeline, sync |
| Settings | user accounts (admin) |
| Profile / Account | current user, sign out |

Rules the UI keeps: the AI only proposes; a teacher action finalizes every record; "Not observed"
is shown in neutral grey and never as absent; photos are never stored in the browser.

## Checks

```bash
npm run lint
npm run build
node ../scripts/ui_smoke_test.cjs   # full teacher flow in Chromium against a running stack
```
