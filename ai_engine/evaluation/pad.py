"""
Presentation attack (PAD) exposure measurement, following the ISO/IEC 30107-3 approach.

The system has NO presentation attack detection. This harness measures how exposed it is, per
attack type, so the risk is reported honestly and any Phase 2 mitigation (liveness cues, IR or
depth sensing) can be compared against a baseline. It never produces an anti-spoofing claim.

Dataset layout (consented subjects only; keep it out of Git):

    <root>/enroll/<student_id>/*.jpg              genuine enrollment photos
    <root>/attacks/<attack_type>/<student_id>__<anything>.<jpg|png|mp4|avi|mov>
                                                    e.g. printed_photo/, screen_photo/, video_replay/
    <root>/bona_fide/<student_id>__<anything>.<…>   optional genuine live presentations

Metrics:
    APCER (per attack type)  share of attack presentations that made the targeted student a
                             PRESENT_CANDIDATE (lower is better; today expect it high)
    BPCER                    share of bona fide presentations where the student was NOT a
                             PRESENT_CANDIDATE
"""

import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

import cv2

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}


@dataclass
class PADReport:
    attack_types: Dict[str, Dict[str, float]] = field(default_factory=dict)
    bona_fide: Optional[Dict[str, float]] = None
    model_version: str = ""
    note: str = ("No presentation attack detection is implemented. APCER here measures exposure, "
                 "not protection. Report per attack type; never as a single 'spoof-proof' figure.")


def _target(path: Path) -> str:
    return path.stem.split("__", 1)[0]


def _as_clip(path: Path, workdir: Path, seconds: int = 30, fps: int = 5) -> str:
    """Images are presented as a static clip for the whole capture window."""
    if path.suffix.lower() in VIDEO_EXT:
        return str(path)
    img = cv2.imread(str(path))
    if img is None:
        raise ValueError(f"unreadable image {path.name}")
    out = workdir / f"{path.stem}.avi"
    w = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"MJPG"), fps, (img.shape[1], img.shape[0]))
    for _ in range(seconds * fps):
        w.write(img)
    w.release()
    return str(out)


def _present(pipeline, clip: str, templates, roster, target: str) -> bool:
    from ai_engine.camera_input import CameraInputAdapter
    from shared.schemas import SessionContext

    ctx = SessionContext(
        session_id="PAD", class_id="PAD", subject_id="PAD", teacher_id="PAD", permit_id="PAD", duration_seconds=30,
        permit_expires_at=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
    )
    result = pipeline.process_session(ctx, CameraInputAdapter(source=clip), templates, roster)
    return any(c.student_id == target and c.candidate_state.value == "PRESENT_CANDIDATE" for c in result.candidates)


def evaluate(root: str, pipeline=None) -> PADReport:
    from ai_engine.enrollment import FaceEnroller
    from ai_engine.pipeline import AIEnginePipeline

    base = Path(root)
    pipeline = pipeline or AIEnginePipeline()
    enroller = FaceEnroller(detector=pipeline.detector, encoder=pipeline.encoder)

    templates = []
    for person in sorted(p for p in (base / "enroll").iterdir() if p.is_dir()):
        imgs = [cv2.imread(str(f)) for f in sorted(person.iterdir()) if f.suffix.lower() in IMAGE_EXT]
        res = enroller.enroll_images(person.name, person.name, [i for i in imgs if i is not None])
        if res.success:
            templates.append(res.template)
    roster = [t.student_id for t in templates]
    report = PADReport(model_version=pipeline.encoder.model_version)

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        attacks = base / "attacks"
        for attack_dir in sorted(p for p in attacks.iterdir() if p.is_dir()) if attacks.exists() else []:
            files = [f for f in sorted(attack_dir.iterdir()) if f.suffix.lower() in IMAGE_EXT | VIDEO_EXT]
            accepted = sum(_present(pipeline, _as_clip(f, work), templates, roster, _target(f)) for f in files)
            report.attack_types[attack_dir.name] = {
                "presentations": len(files),
                "accepted_as_present": accepted,
                "APCER": round(accepted / len(files), 4) if files else 0.0,
            }
        bona = base / "bona_fide"
        if bona.exists():
            files = [f for f in sorted(bona.iterdir()) if f.suffix.lower() in IMAGE_EXT | VIDEO_EXT]
            rejected = sum(not _present(pipeline, _as_clip(f, work), templates, roster, _target(f)) for f in files)
            report.bona_fide = {"presentations": len(files), "rejected": rejected,
                                "BPCER": round(rejected / len(files), 4) if files else 0.0}
    return report


def format_report(report: PADReport) -> List[str]:
    lines = [f"Presentation attack exposure · {report.model_version}", ""]
    lines.append(f"{'attack type':<22}{'presentations':>14}{'accepted':>10}{'APCER':>8}")
    for name, m in report.attack_types.items():
        lines.append(f"{name:<22}{m['presentations']:>14}{m['accepted_as_present']:>10}{m['APCER']:>8.2f}")
    if report.bona_fide:
        b = report.bona_fide
        lines.append(f"\nbona fide: {b['presentations']} presentations, {b['rejected']} rejected, BPCER {b['BPCER']:.2f}")
    lines.append("\n" + report.note)
    return lines
