"""
Measure presentation-attack exposure per attack type (see ai_engine/evaluation/pad.py for the
dataset layout). Consented subjects only; never commit the dataset.

    python scripts/pad_evaluation.py --data pad_data [--json pad_report.json]
"""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    ap = argparse.ArgumentParser(description="Presentation attack exposure (APCER per attack type)")
    ap.add_argument("--data", required=True)
    ap.add_argument("--json")
    args = ap.parse_args()

    from ai_engine.evaluation.pad import evaluate, format_report

    report = evaluate(args.data)
    print("\n".join(format_report(report)))
    if args.json:
        Path(args.json).write_text(json.dumps(asdict(report), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
