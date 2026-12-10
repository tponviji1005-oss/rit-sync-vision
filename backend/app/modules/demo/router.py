"""
RIT Sync Vision - Laptop camera demo API (only with DEMO_MODE=true; refused in production).

GET    /api/v1/demo/status                       demo classroom, roster and the current run
POST   /api/v1/demo/students                     add a person to the Demo roster
POST   /api/v1/demo/students/{student_id}/face   enroll from 1-5 webcam snapshots (consent required)
DELETE /api/v1/demo/students/{student_id}        wipe the template and remove from the roster
POST   /api/v1/demo/runs                         open a real session + signed permit in the Demo classroom
GET    /api/v1/demo/runs/{session_id}            capture status and live statistics
POST   /api/v1/demo/runs/{session_id}/stop       stop the capture early
WS     /api/v1/demo/runs/{session_id}/stream     browser camera frames in, live boxes and counters out

Review and finalize use the normal attendance endpoints, exactly as a teacher does.

WebSocket protocol
  1. Client sends text: {"type": "start", "token": <access token>, "permit_token": <permit>}
     (tokens go in the first message, never in the URL, so they stay out of access logs)
  2. Server checks the account, the run and the permit, then answers {"type": "ready"}
  3. Client sends binary JPEG frames (about 5-10 per second); the capture starts with the first one
  4. Server sends {"type": "frame", ...boxes and labels..., "stats": {...}} and {"type": "state", ...}
  5. Client may send {"type": "stop"}; when the window ends the server sends {"type": "done", ...}
     Closing the socket mid-run ends the capture as a camera fault (candidates go to Needs review).
"""

import asyncio
import json
import logging
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field

from backend.app.database.session import get_db
from backend.app.modules.authentication.dependencies import get_current_user
from backend.app.modules.camera.runner import capture_manager
from backend.app.modules.demo.service import demo_service
from backend.app.modules.users.models import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/demo", tags=["Demo (laptop camera)"])

START_TIMEOUT_SECONDS = 10
FIRST_FRAME_TIMEOUT_SECONDS = 15


class DemoStudentCreate(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field("", max_length=100)


class DemoRunCreate(BaseModel):
    duration_seconds: int = Field(30, ge=30, le=120, description="Capture window (30-120 s)")


def demo_user(current_user: User = Depends(get_current_user)) -> User:
    demo_service.require_demo_user(current_user)
    return current_user


def _student_view(s) -> dict:
    return {"student_id": s.student_id, "name": f"{s.first_name} {s.last_name}".strip(),
            "is_enrolled": bool(s.is_enrolled)}


def _run_view(run) -> Optional[dict]:
    if run is None:
        return None
    job = capture_manager.get(run.session_id)
    return {
        "session_id": run.session_id,
        "duration_seconds": run.duration_seconds,
        "created_at": run.created_at,
        "capture": job.to_status().model_dump() if job else None,
        "stats": run.stats.snapshot(),
    }


@router.get("/status", summary="Demo Status")
def demo_status(db=Depends(get_db), user: User = Depends(demo_user)):
    classroom, subject = demo_service.ensure_fixtures(db)
    from backend.app.modules.demo import scope

    return {
        "enabled": True,
        "is_demo_user": scope.is_demo_user(user),
        "classroom": {"id": classroom.id, "room_number": classroom.room_number, "name": classroom.name},
        "subject": {"id": subject.id, "subject_code": subject.subject_code, "name": subject.name},
        "roster": [_student_view(s) for s in demo_service.roster(db)],
        "active_run": _run_view(demo_service.active_run()),
    }


@router.post("/students", status_code=status.HTTP_201_CREATED, summary="Add Demo Person")
def add_student(body: DemoStudentCreate, db=Depends(get_db), user: User = Depends(demo_user)):
    return _student_view(demo_service.create_student(db, body.first_name.strip(), body.last_name.strip()))


@router.post("/students/{student_id}/face", summary="Enroll Demo Person From Webcam Snapshots")
async def enroll_student(
    student_id: str,
    images: List[UploadFile] = File(..., description="1-5 webcam snapshots, each with exactly one face"),
    consent: bool = Form(False, description="The person agreed to enrollment for this demo"),
    db=Depends(get_db),
    user: User = Depends(demo_user),
):
    from backend.app.modules.face_registration.service import MAX_IMAGE_BYTES, face_registration_service

    if not consent:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Consent is required before enrollment")
    student = demo_service.demo_student(db, student_id)
    blobs = [await f.read(MAX_IMAGE_BYTES + 1) for f in images]
    return face_registration_service.enroll(db, student.student_id, blobs, actor=user)


@router.delete("/students/{student_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Remove Demo Person")
def remove_student(student_id: str, db=Depends(get_db), user: User = Depends(demo_user)):
    demo_service.remove_student(db, student_id, actor=user)


@router.post("/runs", status_code=status.HTTP_201_CREATED, summary="Open a Demo Run")
def start_run(body: DemoRunCreate, db=Depends(get_db), user: User = Depends(demo_user)):
    return demo_service.start_run(db, user, body.duration_seconds)


@router.get("/runs/{session_id}", summary="Demo Run Status and Statistics")
def run_status(session_id: str, user: User = Depends(demo_user)):
    return _run_view(demo_service.owned_run(session_id, user))


@router.post("/runs/{session_id}/stop", summary="Stop the Demo Capture")
def stop_run(session_id: str, db=Depends(get_db), user: User = Depends(demo_user)):
    from backend.app.modules.audit_logs.service import AuditAction, audit_service

    run = demo_service.owned_run(session_id, user)
    job = capture_manager.stop(run.session_id)
    audit_service.record(db, AuditAction.CAPTURE_STOP_REQUESTED, "session", run.session_id, actor_id=user.id)
    return job.to_status()


# ---------------------------------------------------------------- live stream

def _authenticate(db, token: str) -> User:
    from backend.app.core.security import decode_access_token
    from backend.app.modules.users.repository import user_repository

    try:
        payload = decode_access_token(token)
        username = payload.get("sub")
        if payload.get("scope") == "camera_capture":
            raise ValueError("a permit is not an access token")
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Could not validate credentials")
    user = user_repository.get_by_username(db, username=username) if username else None
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Could not validate credentials")
    demo_service.require_demo_user(user)
    return user


async def _send(ws: WebSocket, message: dict) -> None:
    await ws.send_text(json.dumps(message, default=str))


@router.websocket("/runs/{session_id}/stream")
async def run_stream(ws: WebSocket, session_id: str):
    from ai_engine.hardware.drivers.browser_stream import create_channel, remove_channel
    from backend.app.database.session import SessionLocal
    from backend.app.modules.ai_processing.router import authorize_capture, require_capture_role
    from backend.app.modules.camera.router import _session
    from shared.schemas import SessionContext

    await ws.accept()
    db = SessionLocal()
    channel = None
    run = None
    listener = None
    try:
        # 1-2. Authenticate, find the run, check the permit: all before any camera is opened
        try:
            first = await asyncio.wait_for(ws.receive_text(), timeout=START_TIMEOUT_SECONDS)
            start = json.loads(first)
            if not isinstance(start, dict) or start.get("type") != "start":
                raise ValueError
        except (asyncio.TimeoutError, ValueError, TypeError):
            await _send(ws, {"type": "error", "detail": "Expected a start message"})
            await ws.close(code=1008)
            return
        try:
            user = _authenticate(db, str(start.get("token") or ""))
            run = demo_service.owned_run(session_id, user)
            require_capture_role()
            session_obj = _session(db, run.session_id, user)
            ctx = SessionContext(
                session_id=session_obj.session_id, class_id=str(session_obj.classroom_id),
                subject_id=str(session_obj.subject_id), teacher_id=str(session_obj.teacher_id),
                permit_id=str(start.get("permit_token") or ""), duration_seconds=run.duration_seconds,
            )
            authorize_capture(db, ctx, user)
            job = capture_manager.get(run.session_id)
            if job is not None:
                raise HTTPException(status.HTTP_409_CONFLICT, detail="This demo run has already captured")
        except HTTPException as exc:
            await _send(ws, {"type": "error", "status": exc.status_code, "detail": exc.detail})
            await ws.close(code=1008)
            return

        channel = create_channel(run.stream_id)
        await _send(ws, {"type": "ready", "session_id": run.session_id, "duration_seconds": run.duration_seconds})

        # 3. Wait for the first frame, then start the real capture on the browser camera
        loop = asyncio.get_running_loop()
        outbox: asyncio.Queue = asyncio.Queue(maxsize=4)

        def push(message: dict) -> None:  # capture thread -> event loop, newest wins
            def put():
                if outbox.full():
                    try:
                        outbox.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                outbox.put_nowait(message)
            loop.call_soon_threadsafe(put)

        try:
            while True:
                msg = await asyncio.wait_for(ws.receive(), timeout=FIRST_FRAME_TIMEOUT_SECONDS)
                if msg.get("type") == "websocket.disconnect":
                    return
                if msg.get("bytes"):
                    channel.push_jpeg(msg["bytes"])
                    break
        except asyncio.TimeoutError:
            await _send(ws, {"type": "error", "detail": "No camera frames arrived"})
            await ws.close(code=1008)
            return

        listener = push
        run.add_listener(listener)
        try:
            job = capture_manager.start(session_obj, ctx, f"browser://{run.stream_id}", "browser", user.id, db,
                                        on_frame=run.on_frame)
        except HTTPException as exc:
            await _send(ws, {"type": "error", "status": exc.status_code, "detail": exc.detail})
            await ws.close(code=1008)
            return
        await _send(ws, {"type": "state", "capture": job.to_status().model_dump()})

        # 4-5. Frames in, live view out, until the capture finishes
        async def receive_frames():
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    return
                if msg.get("bytes"):
                    channel.push_jpeg(msg["bytes"])
                elif msg.get("text"):
                    try:
                        if json.loads(msg["text"]).get("type") == "stop":
                            capture_manager.stop(run.session_id)
                    except Exception:
                        pass

        async def send_updates():
            last_state = None
            while not job.done.is_set():
                try:
                    message = await asyncio.wait_for(outbox.get(), timeout=0.25)
                    await _send(ws, message)
                except asyncio.TimeoutError:
                    pass
                if job.state != last_state:
                    last_state = job.state
                    await _send(ws, {"type": "state", "capture": job.to_status().model_dump()})

        receiver = asyncio.create_task(receive_frames())
        sender = asyncio.create_task(send_updates())
        done, _ = await asyncio.wait({receiver, sender}, return_when=asyncio.FIRST_COMPLETED)
        if receiver in done:
            # The browser went away: end the camera, which the pipeline records as a fault
            remove_channel(run.stream_id)
            channel = None
            await asyncio.to_thread(job.done.wait, 30)
            sender.cancel()
            return
        receiver.cancel()
        await _send(ws, {"type": "done", "capture": job.to_status().model_dump(), "stats": run.stats.snapshot()})
        await ws.close()
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.error("Demo stream %s failed (%s)", session_id, type(exc).__name__)
        try:
            await ws.close(code=1011)
        except Exception:
            pass
    finally:
        if run is not None and listener is not None:
            run.remove_listener(listener)
        if channel is not None:
            remove_channel(channel.stream_id)
        db.close()
