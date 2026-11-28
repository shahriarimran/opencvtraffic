"""Unit tests for run identifiers, checksums, and artifact storage."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

import pytest
import yaml

from traffic_junction.domain.exceptions import ArtifactStorageError
from traffic_junction.domain.models import VideoMetadata
from traffic_junction.storage import artifact_store as store_module
from traffic_junction.storage.artifact_store import LocalArtifactStore, generate_run_id
from traffic_junction.video_io.checksum import calculate_sha256

RUN_ID_PATTERN = re.compile(r"^\d{8}T\d{6}Z_[0-9a-f]{8}$")


def test_run_id_has_expected_format() -> None:
    assert RUN_ID_PATTERN.fullmatch(generate_run_id())


def test_run_ids_are_unique() -> None:
    run_ids = {generate_run_id() for _ in range(100)}
    assert len(run_ids) == 100


def test_checksum_is_calculated_in_streamed_chunks(tmp_path: Path) -> None:
    content = (b"traffic-video-fixture" * 1000) + b"end"
    path = tmp_path / "fixture.mp4"
    path.write_bytes(content)

    assert calculate_sha256(path, chunk_size=17) == hashlib.sha256(content).hexdigest()


def test_artifact_directory_collision_is_rejected(tmp_path: Path) -> None:
    store = LocalArtifactStore(tmp_path / "artifacts")
    store.create_run_directory("fixed_run")

    with pytest.raises(ArtifactStorageError, match="already exists"):
        store.create_run_directory("fixed_run")


def test_artifact_base_path_must_be_a_directory(tmp_path: Path) -> None:
    base_path = tmp_path / "artifacts"
    base_path.write_text("not a directory", encoding="utf-8")

    with pytest.raises(ArtifactStorageError, match="base path is not a directory"):
        LocalArtifactStore(base_path).create_run_directory("fixed_run")


def test_store_refuses_to_add_files_to_an_unowned_run(tmp_path: Path) -> None:
    base_path = tmp_path / "artifacts"
    existing_run = base_path / "existing_run"
    existing_run.mkdir(parents=True)
    store = LocalArtifactStore(base_path)

    with pytest.raises(ArtifactStorageError, match="unowned"):
        store.write_json(existing_run, "manifest.json", {})


def test_json_and_yaml_artifacts_are_written_without_overwrite(tmp_path: Path) -> None:
    store = LocalArtifactStore(tmp_path / "artifacts")
    run_directory = store.create_run_directory("fixed_run")
    metadata = VideoMetadata(
        video_id="0123456789abcdef",
        source_path="junction.mp4",
        checksum_sha256="a" * 64,
        width_px=640,
        height_px=480,
        fps=25,
        frame_count=50,
        duration_s=2,
        file_size_bytes=123,
    )

    json_path = store.write_json(run_directory, "video_metadata.json", metadata)
    yaml_path = store.write_yaml(
        run_directory,
        "resolved_config.yaml",
        {"scene": {"scene_id": "scene-a"}},
    )

    assert json.loads(json_path.read_text(encoding="utf-8"))["width_px"] == 640
    assert "\n  \"source_path\"" in json_path.read_text(encoding="utf-8")
    assert yaml.safe_load(yaml_path.read_text(encoding="utf-8"))["scene"]["scene_id"] == "scene-a"
    with pytest.raises(ArtifactStorageError, match="not be overwritten"):
        store.write_json(run_directory, "video_metadata.json", metadata)


def test_json_writer_rejects_non_standard_nan_values(tmp_path: Path) -> None:
    store = LocalArtifactStore(tmp_path / "artifacts")
    run_directory = store.create_run_directory("fixed_run")

    with pytest.raises(ArtifactStorageError, match="Could not write JSON"):
        store.write_json(run_directory, "invalid.json", {"value": math.nan})

    assert not (run_directory / "invalid.json").exists()
    assert not list(run_directory.glob(".*.tmp"))


def test_text_artifact_publication_failure_leaves_no_final_or_temporary_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = LocalArtifactStore(tmp_path / "artifacts")
    run_directory = store.create_run_directory("fixed_run")

    def fail_link(_: object, __: object) -> None:
        raise OSError("simulated publication failure")

    monkeypatch.setattr(store_module.os, "link", fail_link)

    with pytest.raises(ArtifactStorageError, match="publication failure"):
        store.write_json(run_directory, "manifest.json", {"status": "completed"})

    assert not (run_directory / "manifest.json").exists()
    assert not list(run_directory.glob(".*.tmp"))


def test_text_artifact_interrupt_leaves_no_final_or_temporary_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = LocalArtifactStore(tmp_path / "artifacts")
    run_directory = store.create_run_directory("fixed_run")

    def interrupt_link(_: object, __: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(store_module.os, "link", interrupt_link)

    with pytest.raises(KeyboardInterrupt):
        store.write_json(run_directory, "manifest.json", {"status": "completed"})

    assert not (run_directory / "manifest.json").exists()
    assert not list(run_directory.glob(".*.tmp"))
