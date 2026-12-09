"""
Mechanics of the presentation-attack harness, with a public-domain sample face.
It also documents today's honest baseline: a photo of an enrolled face IS accepted (no PAD).
"""

import cv2
import numpy as np
import pytest

from ai_engine.evaluation.pad import evaluate, format_report

sk_data = pytest.importorskip("skimage.data")


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    root = tmp_path_factory.mktemp("pad")
    face = cv2.cvtColor(sk_data.astronaut(), cv2.COLOR_RGB2BGR)
    (root / "enroll" / "S1").mkdir(parents=True)
    cv2.imwrite(str(root / "enroll" / "S1" / "a.jpg"), face)
    (root / "attacks" / "printed_photo").mkdir(parents=True)
    cv2.imwrite(str(root / "attacks" / "printed_photo" / "S1__print1.jpg"), face)
    (root / "attacks" / "blank_screen").mkdir(parents=True)
    cv2.imwrite(str(root / "attacks" / "blank_screen" / "S1__off.jpg"), np.full((480, 640, 3), 30, np.uint8))
    (root / "bona_fide").mkdir()
    cv2.imwrite(str(root / "bona_fide" / "S1__live.jpg"), face)
    return root


def test_harness_reports_per_attack_type(dataset):
    report = evaluate(str(dataset))
    assert set(report.attack_types) == {"printed_photo", "blank_screen"}
    # Honest baseline: without PAD, a photo of the enrolled face is accepted
    assert report.attack_types["printed_photo"]["APCER"] == 1.0
    assert report.attack_types["blank_screen"]["APCER"] == 0.0
    assert report.bona_fide["BPCER"] == 0.0
    text = "\n".join(format_report(report))
    assert "No presentation attack detection is implemented" in text
