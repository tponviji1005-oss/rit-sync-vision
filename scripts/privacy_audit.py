"""
Privacy audit for CI and before every release. Fails (exit 1) if:
- image/video/array files exist under storage/ or logs/ (raw frames must never be persisted);
- log files contain base64 images or embedding-like float dumps;
- Git tracks footage, face images, model weights, databases or .env files in data folders.

    python scripts/privacy_audit.py
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DATA_DIRS = ("storage/", "logs/", "recordings/", "evaluation_data/", "reports/evaluation/")
FORBIDDEN_TRACKED_EXT = {".onnx", ".db", ".sqlite", ".npy", ".npz", ".mp4", ".avi", ".mov", ".mkv"}
ALLOWED_TRACKED = {".gitkeep", "README.md"}


def tracked_files():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
    return out.stdout.splitlines() if out.returncode == 0 else []


def main() -> int:
    from ai_engine.privacy.frame_handler import PrivacyAuditor

    problems = []
    clean, violations = PrivacyAuditor.audit_storage_cleanliness(str(ROOT))
    problems += [f"media file in storage/logs: {v}" for v in violations]
    clean, violations = PrivacyAuditor.audit_logs_for_biometrics(str(ROOT))
    problems += [f"biometric data in log: {v}" for v in violations]

    for f in tracked_files():
        p = Path(f)
        if f.startswith(DATA_DIRS) and p.name not in ALLOWED_TRACKED:
            problems.append(f"tracked file in a data folder: {f}")
        if p.suffix.lower() in FORBIDDEN_TRACKED_EXT:
            problems.append(f"tracked model/data/footage file: {f}")
        if p.name == ".env" or (p.name.startswith(".env.") and p.name != ".env.example"):
            problems.append(f"tracked environment file: {f}")

    if problems:
        print("Privacy audit FAILED:")
        for line in problems:
            print("  -", line)
        return 1
    print("Privacy audit passed: no frames, face media, weights, databases or secrets in data folders or Git.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
