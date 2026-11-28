"""Tests for detection-only annotated video output."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from traffic_junction.domain.enums import TrackingState, VehicleClass
from traffic_junction.domain.exceptions import ReportingError
from traffic_junction.domain.models import BoundingBox, TrackObservation
from traffic_junction.reporting import annotated_video as video_module
from traffic_junction.reporting.annotated_video import AnnotatedVideoWriter


class FakeVideoWriter:
    """Minimal writer that materializes bytes like a native codec."""

    def __init__(self, path: str, *, opened: bool = True, fail_write: bool = False):
        self.path = Path(path)
        self.opened = opened
        self.fail_write = fail_write
        self.released = False
        self.written_frames: list[object] = []
        if opened:
            self.path.write_bytes(b"mp4")

    def isOpened(self) -> bool:  # noqa: N802
        return self.opened

    def write(self, frame: object) -> None:
        if self.fail_write:
            raise RuntimeError("codec write failed")
        self.written_frames.append(frame)

    def release(self) -> None:
        self.released = True


def test_writer_finalizes_video_and_annotates_a_copy(tmp_path: Path) -> None:
    created: list[FakeVideoWriter] = []

    def factory(path: str, _: float, __: tuple[int, int]) -> FakeVideoWriter:
        writer = FakeVideoWriter(path)
        created.append(writer)
        return writer

    frame = np.zeros((24, 32, 3), dtype=np.uint8)
    with AnnotatedVideoWriter(
        tmp_path,
        width_px=32,
        height_px=24,
        fps=25,
        writer_factory=factory,
        video_validator=lambda _: None,
    ) as writer:
        writer.write(frame, [], frame_index=0)

    assert writer.target_path.read_bytes() == b"mp4"
    assert created[0].released
    assert len(created[0].written_frames) == 1
    assert created[0].written_frames[0] is not frame


def test_writer_releases_resource_when_initialization_fails(
    tmp_path: Path,
) -> None:
    fake = FakeVideoWriter(str(tmp_path / "unused"), opened=False)

    with pytest.raises(ReportingError, match="could not initialize"):
        with AnnotatedVideoWriter(
            tmp_path,
            width_px=32,
            height_px=24,
            fps=25,
            writer_factory=lambda *_: fake,
            video_validator=lambda _: None,
        ):
            pass

    assert fake.released


@pytest.mark.parametrize("failure", ["shape", "codec"])
def test_writer_aborts_and_releases_after_frame_failure(
    tmp_path: Path,
    failure: str,
) -> None:
    fake: FakeVideoWriter | None = None

    def factory(path: str, _: float, __: tuple[int, int]) -> FakeVideoWriter:
        nonlocal fake
        fake = FakeVideoWriter(path, fail_write=failure == "codec")
        return fake

    writer = AnnotatedVideoWriter(
        tmp_path,
        width_px=32,
        height_px=24,
        fps=25,
        writer_factory=factory,
        video_validator=lambda _: None,
    )
    with pytest.raises(ReportingError):
        with writer:
            shape = (23, 32, 3) if failure == "shape" else (24, 32, 3)
            writer.write(np.zeros(shape, dtype=np.uint8), [], frame_index=0)

    assert fake is not None
    assert fake.released
    assert not writer.target_path.exists()
    assert not writer.temporary_path.exists()


def test_writer_renders_track_ids_with_bounded_trajectory_tail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake: FakeVideoWriter | None = None
    text_calls: list[tuple[str, tuple[int, int], float]] = []
    original_put_text = video_module.cv2.putText

    def capture_put_text(
        image: object,
        text: str,
        origin: tuple[int, int],
        font_face: int,
        font_scale: float,
        color: tuple[int, int, int],
        thickness: int,
        line_type: int,
    ) -> object:
        text_calls.append((text, origin, font_scale))
        return original_put_text(
            image,
            text,
            origin,
            font_face,
            font_scale,
            color,
            thickness,
            line_type,
        )

    monkeypatch.setattr(video_module.cv2, "putText", capture_put_text)

    def factory(path: str, _: float, __: tuple[int, int]) -> FakeVideoWriter:
        nonlocal fake
        fake = FakeVideoWriter(path)
        return fake

    writer = AnnotatedVideoWriter(
        tmp_path,
        width_px=32,
        height_px=24,
        fps=25,
        trajectory_tail_length=2,
        writer_factory=factory,
        video_validator=lambda _: None,
    )
    frame = np.zeros((24, 32, 3), dtype=np.uint8)
    with writer:
        for frame_index in range(3):
            observation = TrackObservation(
                run_id="run-video",
                frame_index=frame_index,
                timestamp_s=frame_index / 25,
                track_id="car:7",
                vehicle_class=VehicleClass.CAR,
                confidence=0.88,
                bbox=BoundingBox(x1=2, y1=3, x2=12, y2=18),
                representative_x=7,
                representative_y=18,
                tracking_state=TrackingState.ACTIVE,
                source_detection_id=f"run-video:{frame_index}:0",
            )
            writer.write(
                frame,
                [],
                frame_index=frame_index,
                track_observations=[observation],
            )
        assert len(writer._trajectories["car:7"]) == 2

    assert fake is not None
    assert len(fake.written_frames) == 3
    track_label, track_origin, track_scale = next(
        call for call in text_calls if call[0].startswith("car #car:7")
    )
    (track_width, _), _ = video_module.cv2.getTextSize(
        track_label,
        video_module.cv2.FONT_HERSHEY_SIMPLEX,
        track_scale,
        1,
    )
    assert track_origin[0] >= 0
    assert track_origin[0] + track_width <= 32
    assert ("frame 0", (8, 16), 0.55) in text_calls


def test_writer_rejects_unreadable_candidate_before_publication(
    tmp_path: Path,
) -> None:
    fake: FakeVideoWriter | None = None

    def factory(path: str, _: float, __: tuple[int, int]) -> FakeVideoWriter:
        nonlocal fake
        fake = FakeVideoWriter(path)
        return fake

    def reject(_: Path) -> None:
        raise ReportingError("candidate is unreadable")

    writer = AnnotatedVideoWriter(
        tmp_path,
        width_px=32,
        height_px=24,
        fps=25,
        writer_factory=factory,
        video_validator=reject,
    )

    with pytest.raises(ReportingError, match="unreadable"):
        with writer:
            writer.write(
                np.zeros((24, 32, 3), dtype=np.uint8),
                [],
                frame_index=0,
            )

    assert fake is not None
    assert fake.released
    assert not writer.target_path.exists()
    assert not writer.temporary_path.exists()
