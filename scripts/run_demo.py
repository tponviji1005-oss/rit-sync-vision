"""
One-command demo of RIT-Sync Vision on a laptop.

    python scripts/run_demo.py            # start backend + web app with demo data, open http://localhost:5173
    python scripts/run_demo.py --check    # same, then run the browser smoke test and exit (CI / release check)

What it does:
1. downloads the face models if missing (scripts/download_models.py);
2. starts the backend on a fresh demo database (storage/database/demo.db) with a first admin;
3. seeds a teacher, a classroom, a subject, two students, a face enrollment for one of them
   (public-domain sample image), and a 30 s demo clip in recordings/;
4. starts the web app (Vite) and prints the sign-in details.
Needs: Python requirements, scikit-image, Node 22 (npm ci in frontend/ is run if needed).
The demo uses sample data only; never real students.
"""

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO_DB = ROOT / "storage" / "database" / "demo.db"
CLIP = ROOT / "recordings" / "demo-class.avi"
API = "http://127.0.0.1:8000"
UI = "http://localhost:5173"
ADMIN = ("admin", "AdminPass123!")
TEACHER = ("teacher1", "TeacherPass123!")
DEMO = ("demo", "DemoPass123!")  # laptop camera Demo dashboard account (DEMO_MODE)
FAKE_CAMERA = ROOT / "storage" / "temporary" / "demo-camera.y4m"
SEEN, UNSEEN = "RIT2026CS001", "RIT2026CS002"


def sample_face():
    import cv2
    from skimage import data

    return cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)


def make_clip(face) -> None:
    import cv2

    CLIP.parent.mkdir(exist_ok=True)
    w = cv2.VideoWriter(str(CLIP), cv2.VideoWriter_fourcc(*"MJPG"), 5, (face.shape[1], face.shape[0]))
    for _ in range(150):
        w.write(face)
    w.release()


def make_fake_camera(face) -> None:
    """A short .y4m clip of the sample face, used as Chromium's fake webcam in --check."""
    import cv2
    import numpy as np

    frame = cv2.resize(face, (640, 480))
    FAKE_CAMERA.parent.mkdir(parents=True, exist_ok=True)
    with open(FAKE_CAMERA, "wb") as f:
        f.write(b"YUV4MPEG2 W640 H480 F10:1 Ip A1:1 C420jpeg\n")
        for i in range(40):  # a slight sway, as a real person in front of a webcam
            dx = int(round(4 * np.sin(i / 40 * 2 * np.pi)))
            shifted = np.roll(frame, dx, axis=1)
            f.write(b"FRAME\n" + cv2.cvtColor(shifted, cv2.COLOR_BGR2YUV_I420).tobytes())


def wait_for(url: str, seconds: int = 60) -> None:
    import httpx

    for _ in range(seconds * 4):
        try:
            if httpx.get(url, timeout=1).status_code < 500:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise SystemExit(f"Timed out waiting for {url}")


def seed(face) -> None:
    import cv2
    import httpx

    with httpx.Client(base_url=API, timeout=30) as c:
        token = c.post("/api/v1/auth/login", json={"username": ADMIN[0], "password": ADMIN[1]}).json()["access_token"]
        c.headers["Authorization"] = f"Bearer {token}"
        c.post("/api/v1/users/", json={"username": TEACHER[0], "password": TEACHER[1], "email": "teacher1@demo.local",
                                       "full_name": "Asha Teacher", "role": "teacher"})
        c.post("/api/v1/classrooms/", json={"room_number": "LH-101", "name": "Lecture Hall 101", "capacity": 60})
        c.post("/api/v1/subjects/", json={"subject_code": "CS301", "name": "Artificial Intelligence", "department": "CSE"})
        c.post("/api/v1/students/", json={"student_id": SEEN, "first_name": "Eileen", "last_name": "Collins"})
        c.post("/api/v1/students/", json={"student_id": UNSEEN, "first_name": "Sam", "last_name": "Rivera"})
        ok, jpg = cv2.imencode(".jpg", face)
        r = c.post(f"/api/v1/students/{SEEN}/face", files={"images": ("face.jpg", jpg.tobytes(), "image/jpeg")})
        r.raise_for_status()


def _group() -> dict:
    """Start each server in its own process group, so it can be stopped with all its children."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _stop(p: subprocess.Popen) -> None:
    if p.poll() is not None:
        return
    try:
        if os.name == "nt":
            p.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            os.killpg(p.pid, signal.SIGINT)
        p.wait(timeout=10)
    except Exception:
        if os.name != "nt":
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            p.kill()


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the RIT-Sync Vision demo")
    ap.add_argument("--check", action="store_true", help="run the browser smoke test, then stop")
    args = ap.parse_args()

    subprocess.run([sys.executable, str(ROOT / "scripts" / "download_models.py")], cwd=ROOT, check=True)
    if not (ROOT / "frontend" / "node_modules").exists():
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=ROOT / "frontend", check=True,
                       shell=os.name == "nt")
    DEMO_DB.parent.mkdir(parents=True, exist_ok=True)
    DEMO_DB.unlink(missing_ok=True)
    face = sample_face()
    make_clip(face)

    env = {**os.environ, "DATABASE_URL": f"sqlite:///{DEMO_DB}", "APP_ENV": "development", "CAMERA_URI": "synthetic",
           "FIRST_ADMIN_USERNAME": ADMIN[0], "FIRST_ADMIN_PASSWORD": ADMIN[1],
           "FIRST_ADMIN_EMAIL": "admin@demo.local", "RECORDINGS_DIR": str(CLIP.parent),
           "DEMO_MODE": "true", "DEMO_USERNAME": DEMO[0], "DEMO_PASSWORD": DEMO[1]}
    procs = [subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app", "--port", "8000"],
                              cwd=ROOT, env=env, **_group())]
    try:
        wait_for(f"{API}/health")
        seed(face)
        # Run Vite's own entry point with node (no npx/shell wrapper), so stopping it really stops it
        vite = ROOT / "frontend" / "node_modules" / "vite" / "bin" / "vite.js"
        procs.append(subprocess.Popen(["node", str(vite), "--port", "5173", "--strictPort"], cwd=ROOT / "frontend",
                                      env={**os.environ, "VITE_PROXY_TARGET": API}, **_group()))
        wait_for(f"{UI}/api/v1/health")

        print("\n" + "=" * 70)
        print(f" RIT-Sync Vision demo is running: {UI}")
        print(f"   admin   : {ADMIN[0]} / {ADMIN[1]}")
        print(f"   teacher : {TEACHER[0]} / {TEACHER[1]}")
        print(f"   demo    : {DEMO[0]} / {DEMO[1]}   (laptop camera Demo dashboard)")
        print("   Try: sign in as the teacher, Live Capture → LH-101 + CS301 → Start session,")
        print("        Camera 'Other…' = demo-class.avi (or 'This computer's webcam') → Start capture,")
        print("        then Review attendance and finalize.")
        print("   Demo:  sign in as demo → Turn on camera → enroll yourself → Start capture.")
        print("=" * 70 + "\n")

        if args.check:
            face_path = ROOT / "storage" / "temporary" / "demo-face.jpg"
            import cv2

            cv2.imwrite(str(face_path), face)
            make_fake_camera(face)
            try:
                result = subprocess.run(["node", str(ROOT / "scripts" / "ui_smoke_test.cjs")], cwd=ROOT,
                                        env={**os.environ, "UI_URL": UI, "FACE_IMAGE": str(face_path)})
                demo = subprocess.run(["node", str(ROOT / "scripts" / "demo_dashboard_test.cjs")], cwd=ROOT,
                                      env={**os.environ, "UI_URL": UI, "FAKE_CAMERA": str(FAKE_CAMERA),
                                           "DEMO_USER": DEMO[0], "DEMO_PASS": DEMO[1]})
            finally:
                face_path.unlink(missing_ok=True)
                FAKE_CAMERA.unlink(missing_ok=True)
            return result.returncode or demo.returncode
        print("Press Ctrl+C to stop.")
        while all(p.poll() is None for p in procs):
            time.sleep(1)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for p in procs:
            _stop(p)


if __name__ == "__main__":
    sys.exit(main())
