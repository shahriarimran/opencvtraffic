"""Unit tests around the mocked OpenCV video boundary."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from traffic_junction.domain.exceptions import VideoIngestionError
from traffic_junction.video_io import probe as probe_module


class FakeCapture:
    """Small cv2.VideoCapture stand-in."""

    def __init__(self, *, opened: bool = True, values: dict[int, float] | None = None) -> None:
        self.opened = opened
        self.values = values or {}
        self.released = False

    def isOpened(self) -> bool:  # noqa: N802 - mirrors OpenCV
        return self.opened

    def get(self, property_id: int) -> float:
        return self.values[property_id]

    def release(self) -> None:
        self.released = True


def valid_capture_values() -> dict[int, float]:
    return {
        probe_module.cv2.CAP_PROP_FRAME_WIDTH: 1920.0,
        probe_module.cv2.CAP_PROP_FRAME_HEIGHT: 1080.0,
        probe_module.cv2.CAP_PROP_FPS: 25.0,
        probe_module.cv2.CAP_PROP_FRAME_COUNT: 100.0,
    }


def test_missing_video_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(VideoIngestionError, match="does not exist"):
        probe_module.probe_video(tmp_path / "missing.mp4")


def test_unsupported_video_extension_is_rejected_before_checksum(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "video.avi"
    path.write_bytes(b"not-a-video")
    monkeypatch.setattr(
        probe_module,
        "calculate_sha256",
        lambda _: pytest.fail("unsupported input must not be checksummed"),
    )

    with pytest.raises(VideoIngestionError, match="Only MP4"):
        probe_module.probe_video(path)


def test_valid_video_metadata_is_extracted_and_capture_released(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "video.mp4"
    path.write_bytes(b"fixture")
    capture = FakeCapture(values=valid_capture_values())
    monkeypatch.setattr(probe_module.cv2, "VideoCapture", lambda _: capture)

    metadata = probe_module.probe_video(path)

    assert metadata.width_px == 1920
    assert metadata.height_px == 1080
    assert metadata.duration_s == 4.0
    assert metadata.file_size_bytes == len(b"fixture")
    assert capture.released


def test_checksum_runs_only_after_capture_is_released(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "video.mp4"
    path.write_bytes(b"fixture")
    capture = FakeCapture(values=valid_capture_values())
    monkeypatch.setattr(probe_module.cv2, "VideoCapture", lambda _: capture)

    def checksum_after_release(_: Path) -> str:
        assert capture.released
        return "d" * 64

    monkeypatch.setattr(probe_module, "calculate_sha256", checksum_after_release)

    metadata = probe_module.probe_video(path)

    assert metadata.checksum_sha256 == "d" * 64


def test_unopenable_video_is_rejected_and_capture_released(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "video.mp4"
    path.write_bytes(b"fixture")
    capture = FakeCapture(opened=False)
    monkeypatch.setattr(probe_module.cv2, "VideoCapture", lambda _: capture)

    with pytest.raises(VideoIngestionError, match="could not open"):
        probe_module.probe_video(path)

    assert capture.released


@pytest.mark.parametrize(
    ("property_id", "invalid_value", "message"),
    [
        (probe_module.cv2.CAP_PROP_FRAME_WIDTH, 0.0, "width"),
        (probe_module.cv2.CAP_PROP_FRAME_HEIGHT, -1.0, "height"),
        (probe_module.cv2.CAP_PROP_FPS, 0.0, "FPS"),
        (probe_module.cv2.CAP_PROP_FPS, math.nan, "FPS"),
        (probe_module.cv2.CAP_PROP_FRAME_COUNT, 0.0, "frame count"),
    ],
)
def test_invalid_metadata_is_rejected(
    property_id: int,
    invalid_value: float,
    message: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "video.mp4"
    path.write_bytes(b"fixture")
    values = valid_capture_values()
    values[property_id] = invalid_value
    capture = FakeCapture(values=values)
    monkeypatch.setattr(probe_module.cv2, "VideoCapture", lambda _: capture)

    with pytest.raises(VideoIngestionError, match=message):
        probe_module.probe_video(path)

    assert capture.released
