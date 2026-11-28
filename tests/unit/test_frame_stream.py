"""Unit tests for one-frame-at-a-time video reading."""

from __future__ import annotations

from pathlib import Path

import pytest

from traffic_junction.domain.exceptions import VideoIngestionError
from traffic_junction.video_io import frame_stream as stream_module


class FakeStreamingCapture:
    """Deterministic capture with configurable read behavior."""

    def __init__(
        self,
        frames: list[object],
        *,
        reported_frame_count: int | None = None,
        read_error_at: int | None = None,
    ) -> None:
        self.frames = frames
        self.reported_frame_count = reported_frame_count or len(frames)
        self.read_error_at = read_error_at
        self.read_index = 0
        self.released = False

    def isOpened(self) -> bool:  # noqa: N802
        return True

    def get(self, property_id: int) -> float:
        values = {
            stream_module.cv2.CAP_PROP_FRAME_WIDTH: 640.0,
            stream_module.cv2.CAP_PROP_FRAME_HEIGHT: 480.0,
            stream_module.cv2.CAP_PROP_FPS: 25.0,
            stream_module.cv2.CAP_PROP_FRAME_COUNT: float(self.reported_frame_count),
        }
        return values[property_id]

    def read(self) -> tuple[bool, object | None]:
        if self.read_error_at == self.read_index:
            raise RuntimeError("simulated decoder error")
        if self.read_index >= len(self.frames):
            return False, None
        frame = self.frames[self.read_index]
        self.read_index += 1
        return True, frame

    def release(self) -> None:
        self.released = True


def video_path(tmp_path: Path) -> Path:
    path = tmp_path / "video.mp4"
    path.write_bytes(b"fixture")
    return path


def test_frame_stream_yields_sequential_indexes_and_derived_timestamps(
    tmp_path: Path,
) -> None:
    capture = FakeStreamingCapture([object(), object(), object()])
    stream = stream_module.FrameStream(
        video_path(tmp_path),
        "run-1",
        capture_factory=lambda _: capture,
    )

    with stream:
        packets = list(stream)

    assert [context.frame_index for _, context in packets] == [0, 1, 2]
    assert [context.timestamp_s for _, context in packets] == [0.0, 0.04, 0.08]
    assert all(context.width_px == 640 for _, context in packets)
    assert all(context.height_px == 480 for _, context in packets)
    assert capture.released


def test_frame_stream_honors_max_frames(tmp_path: Path) -> None:
    capture = FakeStreamingCapture([object(), object(), object(), object()])
    stream = stream_module.FrameStream(
        video_path(tmp_path),
        "run-1",
        max_frames=2,
        capture_factory=lambda _: capture,
    )

    with stream:
        packets = list(stream)

    assert len(packets) == 2
    assert capture.read_index == 2
    assert capture.released


def test_frame_stream_rejects_early_end_of_video(tmp_path: Path) -> None:
    capture = FakeStreamingCapture([object()], reported_frame_count=3)
    stream = stream_module.FrameStream(
        video_path(tmp_path),
        "run-1",
        capture_factory=lambda _: capture,
    )

    with pytest.raises(VideoIngestionError, match="Unexpected frame-read failure"):
        with stream:
            list(stream)

    assert capture.released


def test_frame_stream_releases_capture_on_decoder_exception(tmp_path: Path) -> None:
    capture = FakeStreamingCapture(
        [object(), object()],
        read_error_at=1,
    )
    stream = stream_module.FrameStream(
        video_path(tmp_path),
        "run-1",
        capture_factory=lambda _: capture,
    )

    with pytest.raises(VideoIngestionError, match="simulated decoder error"):
        with stream:
            list(stream)

    assert capture.released


def test_frame_stream_releases_capture_when_consumer_raises(tmp_path: Path) -> None:
    capture = FakeStreamingCapture([object(), object()])
    stream = stream_module.FrameStream(
        video_path(tmp_path),
        "run-1",
        capture_factory=lambda _: capture,
    )

    with pytest.raises(RuntimeError, match="consumer failed"):
        with stream:
            for _frame, _context in stream:
                raise RuntimeError("consumer failed")

    assert capture.released
