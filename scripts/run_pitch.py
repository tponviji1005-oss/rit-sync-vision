"""
One command to show the real teacher app at a pitch: your laptop webcam, real people, real AI.

    python scripts/run_pitch.py                 # teacher portal on :5173, camera demo on :5174
    python scripts/run_pitch.py --demo-port 0   # teacher portal only
    python scripts/run_pitch.py --reset         # start over with an empty pitch database (old one kept as a backup)
    python scripts/run_pitch.py --check         # start, check sign-in, AI and camera, then stop
    python scripts/run_pitch.py --api-port 8010 --ui-port 5180   # if 8000/5173 are busy

Unlike run_demo.py (sample face, recorded clip, database wiped on every start), this runs the
real system:
- the laptop webcam is the default camera (CAMERA_URI=0);
- a permanent pitch database (storage/database/pitch.db): people you enroll stay enrolled;
- its own private keys, made once and kept in storage/database/pitch-keys.json (not in Git), so
  face templates are encrypted with a key of their own, not the public development key;
- easy sign-ins (below), a ready classroom (LH-101) and subject (CS301), and no sample students.
The "Try the demo" button on the sign-in page also works (laptop camera Demo dashboard).

Not for production: the sign-ins are well known. Needs the Python requirements and Node 22
(npm ci in frontend/ is run if needed).
"""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_demo import _group, _stop, wait_for  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DB_DIR = ROOT / "storage" / "database"
PITCH_DB = DB_DIR / "pitch.db"
KEYS_FILE = DB_DIR / "pitch-keys.json"

ADMIN = ("admin", "AdminPass123!")
TEACHER = ("teacher1", "TeacherPass123!")
DEMO = ("demo", "DemoPass123!")
CLASSROOM = {"room_number": "LH-101", "name": "Lecture Hall 101", "capacity": 60}
SUBJECT = {"subject_code": "CS301", "name": "Artificial Intelligence", "department": "CSE"}


def port_free(port: int) -> bool:
    """Nothing listening on the port, over IPv4 or IPv6 (Vite's "localhost" is often ::1 only)."""
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                if s.connect_ex((host, port)) == 0:
                    return False
        except OSError:
            pass  # no IPv6 on this machine
    return True


def pitch_keys() -> dict:
    """Private keys for this laptop's pitch database, made once and then reused.

    The template key must stay the same between runs, or enrolled faces can no longer be read."""
    if KEYS_FILE.exists():
        return json.loads(KEYS_FILE.read_text(encoding="utf-8"))
    keys = {"SECRET_KEY": secrets.token_urlsafe(48), "TEMPLATE_ENCRYPTION_KEY": secrets.token_urlsafe(48)}
    KEYS_FILE.write_text(json.dumps(keys, indent=2), encoding="utf-8")
    return keys


def reset_database() -> None:
    """Start over: keep the old pitch database (and its keys) as a dated backup, never delete it."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for f in (PITCH_DB, KEYS_FILE):
        if f.exists():
            backup = f.with_name(f"{f.name}.bak-{stamp}")
            f.rename(backup)
            print(f"Backed up {f.name} -> {backup.name}")


def seed(api: str) -> None:
    """Make sure the teacher, classroom and subject exist (safe to run on every start)."""
    import httpx

    with httpx.Client(base_url=api, timeout=30) as c:
        r = c.post("/api/v1/auth/login", json={"username": ADMIN[0], "password": ADMIN[1]})
        if r.status_code != 200:
            raise SystemExit(f"Admin sign-in failed ({r.status_code}). The pitch database has a different "
                             f"admin password; run with --reset to start a fresh one.")
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

        users = {u["username"] for u in c.get("/api/v1/users/").json()}
        if TEACHER[0] not in users:
            c.post("/api/v1/users/", json={"username": TEACHER[0], "password": TEACHER[1],
                                           "email": "teacher1@pitch.local", "full_name": "Asha Teacher",
                                           "role": "teacher"}).raise_for_status()
        rooms = {x["room_number"] for x in c.get("/api/v1/classrooms/").json()}
        if CLASSROOM["room_number"] not in rooms:
            c.post("/api/v1/classrooms/", json=CLASSROOM).raise_for_status()
        codes = {x["subject_code"] for x in c.get("/api/v1/subjects/").json()}
        if SUBJECT["subject_code"] not in codes:
            c.post("/api/v1/subjects/", json=SUBJECT).raise_for_status()


def health_report(api: str) -> bool:
    """Sign in as each account and check the AI models and the webcam. True if all is well."""
    import httpx

    ok = True
    tokens = {}
    for user, password in (ADMIN, TEACHER, DEMO):
        r = httpx.post(f"{api}/api/v1/auth/login", json={"username": user, "password": password}, timeout=30)
        tokens[user] = r.json().get("access_token") if r.status_code == 200 else None
        ok &= tokens[user] is not None
        print(f"   sign-in {user:<9}: {'ok' if tokens[user] else f'FAILED ({r.status_code})'}")

    headers = {"Authorization": f"Bearer {tokens[TEACHER[0]]}"} if tokens[TEACHER[0]] else {}
    ai = httpx.get(f"{api}/api/v1/attendance/ai-status", headers=headers, timeout=30).json()
    models = ai.get("components", {})
    model_ok = bool(ai.get("model_ready"))
    ok &= model_ok
    print(f"   AI models        : {'ok' if model_ok else 'NOT READY'} "
          f"({models.get('detector', '?')}, {models.get('encoder', '?')})")

    cam = httpx.get(f"{api}/api/v1/ai/hardware", headers=headers, timeout=60).json().get("device", {})
    if cam.get("status") == "ready":
        print("   webcam           : ok")
    else:
        # Not fatal: the browser camera option works even when the server cannot open the webcam
        print(f"   webcam           : not available to the server ({cam.get('status', 'unknown')}). Close other apps "
              f"using the camera, or pick \"This computer's webcam\" in Live Capture.")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the real RIT-Sync Vision teacher app for a pitch")
    ap.add_argument("--reset", action="store_true", help="start over with an empty pitch database")
    ap.add_argument("--check", action="store_true", help="start, check sign-in, AI and camera, then stop")
    ap.add_argument("--no-browser", action="store_true", help="do not open the web browser")
    ap.add_argument("--api-port", type=int, default=8000)
    ap.add_argument("--ui-port", type=int, default=5173, help="teacher portal (default 5173)")
    ap.add_argument("--demo-port", type=int, default=5174,
                    help="camera demo on its own port, signed in separately (default 5174; 0 = off)")
    args = ap.parse_args()

    api, ui = f"http://127.0.0.1:{args.api_port}", f"http://localhost:{args.ui_port}"
    demo_ui = f"http://localhost:{args.demo_port}" if args.demo_port else None
    ports = [p for p in (args.api_port, args.ui_port, args.demo_port) if p]
    busy = [p for p in ports if not port_free(p)]
    if busy:
        step = next(s for s in range(10, 200, 10) if all(port_free(p + s) for p in ports))
        demo_arg = f" --demo-port {args.demo_port + step}" if args.demo_port else ""
        which = f"Ports {', '.join(map(str, busy))} are" if len(busy) > 1 else f"Port {busy[0]} is"
        print(f"{which} already in use (is run_demo.py or another copy running?).\n"
              f"Stop it with Ctrl+C in its window, or use free ports:\n"
              f"  python scripts/run_pitch.py --api-port {args.api_port + step} --ui-port {args.ui_port + step}"
              f"{demo_arg}")
        return 1

    subprocess.run([sys.executable, str(ROOT / "scripts" / "download_models.py")], cwd=ROOT, check=True)
    if not (ROOT / "frontend" / "node_modules").exists():
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=ROOT / "frontend", check=True,
                       shell=os.name == "nt")
    DB_DIR.mkdir(parents=True, exist_ok=True)
    if args.reset:
        reset_database()

    env = {**os.environ, **pitch_keys(),
           "DATABASE_URL": f"sqlite:///{PITCH_DB.as_posix()}", "APP_ENV": "development", "DEBUG": "False",
           "CAMERA_URI": "0", "CORS_ORIGINS": ",".join(u for u in (ui, demo_ui) if u),
           "FIRST_ADMIN_USERNAME": ADMIN[0], "FIRST_ADMIN_PASSWORD": ADMIN[1],
           "FIRST_ADMIN_EMAIL": "admin@pitch.local",
           "DEMO_MODE": "true", "DEMO_USERNAME": DEMO[0], "DEMO_PASSWORD": DEMO[1]}
    procs = [subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app",
                               "--port", str(args.api_port)], cwd=ROOT, env=env, **_group())]
    try:
        wait_for(f"{api}/health")
        seed(api)
        # One web app per port, both on the same API. Separate ports keep separate sign-ins, so the
        # teacher portal and the camera demo can be open side by side.
        vite = ROOT / "frontend" / "node_modules" / "vite" / "bin" / "vite.js"
        for port in (args.ui_port, args.demo_port):
            if port:
                procs.append(subprocess.Popen(["node", str(vite), "--port", str(port), "--strictPort"],
                                              cwd=ROOT / "frontend", env={**os.environ, "VITE_PROXY_TARGET": api},
                                              **_group()))
        wait_for(f"{ui}/api/v1/health")
        if demo_ui:
            wait_for(f"{demo_ui}/api/v1/health")

        print("\n" + "=" * 72)
        print(" RIT-Sync Vision (real teacher app) is running")
        print(f"   Teacher portal : {ui}")
        if demo_ui:
            print(f"   Camera demo    : {demo_ui}   (click \"Try the demo\")")
        print("=" * 72)
        all_ok = health_report(api)
        print("-" * 72)
        print(f"   teacher : {TEACHER[0]} / {TEACHER[1]}")
        print(f"   admin   : {ADMIN[0]} / {ADMIN[1]}")
        print(f"   demo    : \"Try the demo\" button on the sign-in page")
        print("   Pitch flow:")
        print("     1. admin   -> Students: add each person -> Face Registration: upload 1-5 face photos")
        print("     2. teacher -> Live Capture: LH-101 + CS301 -> Start session -> webcam -> Start capture")
        print("     3. teacher -> Review attendance -> Finalize -> Reports")
        print(f"   Data stays in {PITCH_DB.relative_to(ROOT)}; start over with --reset.")
        print("=" * 72 + "\n")

        if args.check:
            print("Pitch check passed." if all_ok else "Pitch check FAILED.")
            return 0 if all_ok else 1
        if not args.no_browser:
            webbrowser.open(ui)
            if demo_ui:
                webbrowser.open(demo_ui)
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
