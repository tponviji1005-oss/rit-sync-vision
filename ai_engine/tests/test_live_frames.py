"""
Per-frame live view (AIEnginePipeline.process_session(on_frame=...)), used by the demo dashboard.

The callback is optional and additive: without it the pipeline behaves exactly as before, with it
the result is the same and each frame reports boxes, quality and a provisional label, never pixels.
"""

from unittest import mock

import cv2
import numpy as np
import pytest

from ai_engine.camera_input import CameraInputAdapter
from ai_engine.pipeline import AIEnginePipeline
from shared.constants import AttendanceCandidateState, SessionState
from shared.schemas import EnrolledTemplate, SessionContext

sk_data = pytest.importorskip("skimage.data")


class FrameListAdapter(CameraInputAdapter):
    """Media-time adapter that yields the given frames in order, then ends normally."""

    def __init__(self, frames):
        super().__init__(source="synthetic", fps_target=1000)
        self.source_kind = self.SOURCE_FILE
        self._frames = list(frames)
        self._n = 0

    def start_capture(self):
        self.fault = None
        self.stopped_by_teacher = False
        self._stop_event.clear()
        self._is_capturing = True
        self._cap = mock.MagicMock()
        self._cap.isOpened.return_value = True
        self._cap.get.return_value = 15.0
        return True

    def _read_frame(self):
        self._n += 1
        if self._n > len(self._frames):
            return False, None
        return True, self._frames[self._n - 1].copy()


def ctx():
    return SessionContext(session_id="LIVE-1", class_id="C", subject_id="S", teacher_id="T",
                          permit_id="P", duration_seconds=30)


@pytest.fixture(scope="module")
def pipeline():
    return AIEnginePipeline(encoder_backend="gradient")


@pytest.fixture(scope="module")
def face():
    return cv2.resize(cv2.cvtColor(sk_data.astronaut(), cv2.COLOR_RGB2BGR), (640, 480))


@pytest.fixture(scope="module")
def template(pipeline, face):
    usable = [d for d in pipeline.detector.detect_faces(face) if d.quality.is_usable]
    if not usable:
        pytest.skip("Sample face not usable under current quality thresholds")
    emb = pipeline.encoder.encode(usable[0].face_crop, enforce_quality=False)
    return EnrolledTemplate(student_id="S1", student_name="Astro", embedding=emb,
                            model_version=pipeline.encoder.model_version, created_at="2026-12-10T00:00:00Z")


def template_embedding_dim(pipeline, face):
    usable = [d for d in pipeline.detector.detect_faces(face) if d.quality.is_usable]
    return pipeline.encoder.encode(usable[0].face_crop, enforce_quality=False)


def _no_pixels(value):
    if isinstance(value, np.ndarray) or isinstance(value, (bytes, bytearray)):
        return False
    if isinstance(value, dict):
        return all(_no_pixels(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return all(_no_pixels(v) for v in value)
    return isinstance(value, (str, int, float, bool, type(None)))


def test_each_frame_reports_boxes_and_a_live_label(pipeline, face, template):
    payloads = []
    result = pipeline.process_session(ctx(), FrameListAdapter([face] * 12), [template], ["S1", "S2"],
                                      on_frame=payloads.append)
    assert result.status == SessionState.COMPLETED
    assert len(payloads) == result.total_frames_processed == 12
    first, last = payloads[0], payloads[-1]
    assert first["frame_width"] == 640 and first["frame_height"] == 480
    assert first["faces"], "the sample face is detected in the first frame"
    box = first["faces"][0]["bbox"]
    assert 0 <= box["x"] < 640 and 0 <= box["y"] < 480 and box["width"] > 0 and box["height"] > 0

    # Collecting evidence first, then a confident match once the decision engine's minimum is met
    assert first["faces"][0]["label"]["enough_evidence"] is False
    label = last["faces"][0]["label"]
    assert label["state"] == "MATCHED" and label["student_id"] == "S1" and label["student_name"] == "Astro"
    assert label["enough_evidence"] is True and label["confidence"] > 0
    assert last["total_tracks"] >= 1 and last["frame_processing_ms"] >= 0
    assert all(_no_pixels(p) for p in payloads)


def test_stranger_is_unknown_and_never_named(pipeline, face):
    payloads = []
    dim = len(template_embedding_dim(pipeline, face))
    rng = np.random.default_rng(7)
    vec = rng.standard_normal(dim)
    vec /= np.linalg.norm(vec)
    other = EnrolledTemplate(student_id="S9", student_name="Someone else", embedding=[float(x) for x in vec],
                             model_version=pipeline.encoder.model_version, created_at="2026-12-10T00:00:00Z")
    pipeline.process_session(ctx(), FrameListAdapter([face] * 8), [other], ["S9"], on_frame=payloads.append)
    labels = [f["label"] for p in payloads for f in p["faces"]]
    assert labels and all(lab["student_id"] is None and lab["student_name"] is None for lab in labels)
    assert any(lab["state"] == "UNKNOWN" for lab in labels)


def test_poor_quality_faces_report_reasons(pipeline, face):
    tiny = np.zeros((480, 640, 3), np.uint8)
    tiny[200:260, 300:380] = cv2.resize(face, (80, 60))
    payloads = []
    pipeline.process_session(ctx(), FrameListAdapter([tiny] * 5), [], ["S1"], on_frame=payloads.append)
    faces = [f for p in payloads for f in p["faces"]]
    for f in faces:  # a face this small may or may not be detected; if it is, it must be rejected
        assert f["usable"] is False and f["quality_reasons"]
        assert f["label"]["state"] == "INSUFFICIENT_QUALITY"


def test_result_is_identical_with_and_without_live_view(pipeline, face, template):
    frames = [face] * 10
    plain = pipeline.process_session(ctx(), FrameListAdapter(frames), [template], ["S1", "S2"])
    live = pipeline.process_session(ctx(), FrameListAdapter(frames), [template], ["S1", "S2"], on_frame=lambda p: None)
    assert plain.status == live.status == SessionState.COMPLETED
    assert plain.total_frames_processed == live.total_frames_processed
    assert plain.total_tracks_detected == live.total_tracks_detected

    def states(r):
        return {c.student_id: (c.candidate_state, round(c.confidence, 6), c.evidence_count) for c in r.candidates}
    assert states(plain) == states(live)
    assert states(live)["S1"][0] == AttendanceCandidateState.PRESENT_CANDIDATE


def test_failing_live_view_never_breaks_attendance(pipeline, face, template):
    def broken(_payload):
        raise RuntimeError("UI went away")
    result = pipeline.process_session(ctx(), FrameListAdapter([face] * 10), [template], ["S1"], on_frame=broken)
    assert result.status == SessionState.COMPLETED
    assert result.candidates[0].candidate_state == AttendanceCandidateState.PRESENT_CANDIDATE
