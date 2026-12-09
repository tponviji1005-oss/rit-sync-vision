"""
Edge device benchmark (HARDWARE_READINESS.md section 3).

Run the same script on every candidate device and compare:
    python scripts/benchmark_edge.py                     # table
    python scripts/benchmark_edge.py --json bench.json   # also save the numbers

Measures model load time, detect+encode latency per frame with 1, 4 and 9 faces, end-to-end
processing time of a 30 s capture window, and peak memory. Uses a public-domain sample face
(scikit-image "astronaut"); no personal data. Needs the models (scripts/download_models.py).
"""

import argparse
import json
import platform
import resource
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402


def face_tile(size: int) -> np.ndarray:
    from skimage import data

    img = cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)
    face = img[0:300, 100:400]  # head and shoulders
    return cv2.resize(face, (size, size))


def grid_frame(faces: int, width: int = 1280, height: int = 720) -> np.ndarray:
    frame = np.full((height, width, 3), 90, np.uint8)
    cols = int(np.ceil(np.sqrt(faces)))
    rows = int(np.ceil(faces / cols))
    tile = min(width // cols, height // rows) - 10
    t = face_tile(tile)
    for i in range(faces):
        r, c = divmod(i, cols)
        y, x = r * (tile + 10) + 5, c * (tile + 10) + 5
        frame[y:y + tile, x:x + tile] = t
    return frame


def peak_memory_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / 1024 if platform.system() != "Darwin" else rss / (1024 * 1024)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--frames", type=int, default=30, help="frames per latency measurement")
    ap.add_argument("--json", help="write results to this file")
    args = ap.parse_args()

    from ai_engine.camera_input import CameraInputAdapter
    from ai_engine.pipeline import AIEnginePipeline
    from shared.schemas import SessionContext

    results = {
        "host": platform.node(),
        "machine": platform.machine(),
        "processor": platform.processor() or platform.machine(),
        "python": platform.python_version(),
        "opencv": cv2.__version__,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    t0 = time.perf_counter()
    pipeline = AIEnginePipeline()
    results["model_load_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    results["model_version"] = f"{pipeline.detector.backend_name};{pipeline.encoder.model_version}"

    latency = {}
    for n in (1, 4, 9):
        frame = grid_frame(n)
        detected, times = 0, []
        for _ in range(args.frames):
            t = time.perf_counter()
            dets = pipeline.detector.detect_faces(frame)
            for d in dets:
                if d.quality.is_usable:
                    pipeline.encoder.encode(d.face_crop, enforce_quality=False, source_frame=d.source_frame,
                                            face_row=d.face_row)
                d.release()
            times.append((time.perf_counter() - t) * 1000)
            detected = len(dets)
        latency[str(n)] = {"faces_detected": detected, "ms_per_frame_median": round(statistics.median(times), 1),
                           "ms_per_frame_p95": round(sorted(times)[int(0.95 * (len(times) - 1))], 1)}
    results["latency"] = latency

    with tempfile.TemporaryDirectory() as tmp:
        clip = Path(tmp) / "window.avi"
        frame = grid_frame(4)
        writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"MJPG"), 15, (frame.shape[1], frame.shape[0]))
        for _ in range(15 * 30):
            writer.write(frame)
        writer.release()
        ctx = SessionContext(session_id="BENCH", class_id="C", subject_id="S", teacher_id="T", permit_id="P",
                             duration_seconds=30,
                             permit_expires_at=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat())
        res = pipeline.process_session(ctx, CameraInputAdapter(source=str(clip)), [], [])
        results["window_30s"] = {"frames": res.total_frames_processed, "tracks": res.total_tracks_detected,
                                 "processing_ms": round(res.processing_time_ms, 1), "status": res.status.value,
                                 "realtime_factor": round(30000 / max(res.processing_time_ms, 1), 2)}

    results["peak_memory_mb"] = round(peak_memory_mb(), 1)

    print(f"RIT-Sync Vision edge benchmark · {results['machine']} · OpenCV {results['opencv']}")
    print(f"  models            {results['model_version']}")
    print(f"  model load        {results['model_load_ms']} ms")
    for n, v in latency.items():
        print(f"  {n} face(s)/frame   {v['ms_per_frame_median']} ms median, {v['ms_per_frame_p95']} ms p95 "
              f"({v['faces_detected']} detected)")
    w = results["window_30s"]
    print(f"  30 s window       {w['processing_ms']} ms for {w['frames']} frames "
          f"({w['realtime_factor']}x real time), {w['status']}")
    print(f"  peak memory       {results['peak_memory_mb']} MB")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
