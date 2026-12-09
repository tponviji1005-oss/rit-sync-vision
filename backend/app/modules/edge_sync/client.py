"""
RIT Sync Vision - Edge sync client.

Delivers the outbox to the central server (RUN_MODE=server) over its existing API:
  1. POST /api/v1/sync/sessions    register each edge session (idempotent by session code)
  2. POST /api/v1/sync/attendance  push teacher decisions (idempotent by event_id)

Delivery is at-least-once and safe to repeat: the server answers DUPLICATE for anything it has
already stored. Network or server errors leave events PENDING with exponential backoff
(30 s, 60 s, ... up to 1 h). CONFLICT and REJECTED answers are kept for a person to resolve.
"""

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import httpx

from backend.app.core.config import settings
from backend.app.modules.edge_sync.models import OutboxEvent, OutboxStatus

logger = logging.getLogger(__name__)

BASE_BACKOFF_SECONDS = 30
MAX_BACKOFF_SECONDS = 3600


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _due(ev: OutboxEvent, now: datetime) -> bool:
    if ev.next_attempt_at is None:
        return True
    t = ev.next_attempt_at if ev.next_attempt_at.tzinfo else ev.next_attempt_at.replace(tzinfo=timezone.utc)
    return t <= now


class EdgeSyncClient:
    def __init__(self, server_url: str, username: str, password: str, http: Optional[httpx.Client] = None):
        self.server_url = server_url.rstrip("/")
        self.username = username
        self.password = password
        self.http = http or httpx.Client(timeout=15.0)
        self._token: Optional[str] = None
        self.last_success: Optional[datetime] = None
        self.last_error: Optional[str] = None

    # -- transport
    def _login(self) -> None:
        r = self.http.post(f"{self.server_url}/api/v1/auth/login",
                           json={"username": self.username, "password": self.password})
        r.raise_for_status()
        self._token = r.json()["access_token"]

    def _post(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        if self._token is None:
            self._login()
        r = self.http.post(f"{self.server_url}{path}", json=body, headers={"Authorization": f"Bearer {self._token}"})
        if r.status_code == 401:  # token expired: log in again once
            self._login()
            r = self.http.post(f"{self.server_url}{path}", json=body, headers={"Authorization": f"Bearer {self._token}"})
        if r.status_code >= 500:
            r.raise_for_status()
        return {"status_code": r.status_code, "body": r.json() if r.content else {}}

    # -- outbox handling
    @staticmethod
    def _retry_later(ev: OutboxEvent, error: str, now: datetime) -> None:
        ev.attempts += 1
        delay = min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * (2 ** (ev.attempts - 1)))
        ev.next_attempt_at = now + timedelta(seconds=delay)
        ev.last_error = error

    def push_once(self, db: Any, batch_size: Optional[int] = None) -> Dict[str, int]:
        """Deliver due events once. Returns counts by outcome."""
        now = _now()
        batch_size = batch_size or settings.SYNC_BATCH_SIZE
        stats = {"sessions": 0, "synced": 0, "conflict": 0, "rejected": 0, "retry": 0}
        pending = (
            db.query(OutboxEvent).filter(OutboxEvent.status == OutboxStatus.PENDING).order_by(OutboxEvent.id).all()
        )
        due = [e for e in pending if _due(e, now)]
        sessions = [e for e in due if e.kind == "SESSION"]
        attendance = [e for e in due if e.kind == "ATTENDANCE"]
        blocked_sessions = {e.session_code for e in pending if e.kind == "SESSION"}

        try:
            for ev in sessions:
                res = self._post("/api/v1/sync/sessions", json.loads(ev.payload))
                if res["status_code"] in (200, 201):
                    ev.status, ev.synced_at, ev.last_error = OutboxStatus.SYNCED, now, None
                    stats["sessions"] += 1
                    blocked_sessions.discard(ev.session_code)
                else:
                    ev.status = OutboxStatus.REJECTED
                    ev.last_error = str(res["body"].get("detail", res["status_code"]))[:500]
                    stats["rejected"] += 1
            db.commit()

            # Attendance only after its session exists on the server
            ready = [e for e in attendance if e.session_code not in blocked_sessions]
            for i in range(0, len(ready), batch_size):
                chunk = ready[i:i + batch_size]
                body = {"events": [{"event_id": e.event_id, "event_type": "RECORD_ATTENDANCE", **json.loads(e.payload)}
                                   for e in chunk]}
                res = self._post("/api/v1/sync/attendance", body)
                if res["status_code"] != 200:
                    for e in chunk:
                        self._retry_later(e, f"HTTP {res['status_code']}", now)
                        stats["retry"] += 1
                    continue
                by_id = {r["event_id"]: r for r in res["body"].get("results", [])}
                for e in chunk:
                    r = by_id.get(e.event_id)
                    outcome = (r or {}).get("status")
                    if outcome in ("SYNCED", "DUPLICATE"):
                        e.status, e.synced_at, e.last_error = OutboxStatus.SYNCED, now, None
                        stats["synced"] += 1
                    elif outcome == "CONFLICT":
                        e.status, e.last_error = OutboxStatus.CONFLICT, r.get("message")
                        stats["conflict"] += 1
                    elif outcome == "REJECTED":
                        e.status, e.last_error = OutboxStatus.REJECTED, r.get("message")
                        stats["rejected"] += 1
                    else:
                        self._retry_later(e, "No acknowledgement from server", now)
                        stats["retry"] += 1
            db.commit()
            self.last_success = now
            self.last_error = None
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            db.rollback()
            self.last_error = f"{type(exc).__name__}"
            for ev in db.query(OutboxEvent).filter(OutboxEvent.status == OutboxStatus.PENDING).all():
                if _due(ev, now):
                    self._retry_later(ev, f"Server unreachable ({type(exc).__name__})", now)
                    stats["retry"] += 1
            db.commit()
            logger.warning("Edge sync failed (%s); will retry", type(exc).__name__)
        return stats


class SyncWorker:
    """Background loop on an edge device."""

    def __init__(self):
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.client: Optional[EdgeSyncClient] = None

    def start(self) -> None:
        if not (settings.SYNC_SERVER_URL and settings.SYNC_USERNAME and settings.SYNC_PASSWORD):
            logger.warning("Edge mode without SYNC_SERVER_URL/SYNC_USERNAME/SYNC_PASSWORD: decisions stay queued")
            return
        self.client = EdgeSyncClient(settings.SYNC_SERVER_URL, settings.SYNC_USERNAME, settings.SYNC_PASSWORD)
        self._thread = threading.Thread(target=self._loop, name="edge-sync", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def run_now(self) -> Dict[str, int]:
        from backend.app.database.session import SessionLocal

        if self.client is None:
            if not settings.SYNC_SERVER_URL:
                return {"error": "SYNC_SERVER_URL is not configured"}  # type: ignore[dict-item]
            self.client = EdgeSyncClient(settings.SYNC_SERVER_URL, settings.SYNC_USERNAME, settings.SYNC_PASSWORD)
        db = SessionLocal()
        try:
            return self.client.push_once(db)
        finally:
            db.close()

    def _loop(self) -> None:
        while not self._stop.wait(max(5, settings.SYNC_INTERVAL_SECONDS)):
            try:
                self.run_now()
            except Exception as exc:  # the loop must survive anything
                logger.error("Edge sync loop error (%s)", type(exc).__name__)


sync_worker = SyncWorker()

