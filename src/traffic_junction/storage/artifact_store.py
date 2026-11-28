"""Filesystem-backed storage for initialized analysis runs."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from datetime import UTC, date, datetime
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml

from traffic_junction.domain.exceptions import ArtifactStorageError


def generate_run_id() -> str:
    """Return a readable, collision-resistant, filesystem-safe run ID."""

    timestamp_utc = datetime.now(UTC)
    return f"{timestamp_utc:%Y%m%dT%H%M%SZ}_{uuid4().hex[:8]}"


class LocalArtifactStore:
    """Write one immutable directory per local analysis run."""

    def __init__(self, base_directory: str | Path = "artifacts") -> None:
        """Create a store rooted at *base_directory*.

        The base directory itself may already exist. Individual run
        directories and artifact files are always created exclusively.
        """

        self.base_directory = Path(base_directory)
        self._owned_directories: set[Path] = set()

    def create_run_directory(self, run_id: str) -> Path:
        """Create and return a new run directory without overwriting data."""

        _validate_run_id_component(run_id)
        try:
            self.base_directory.mkdir(parents=True, exist_ok=True)
        except FileExistsError as exc:
            raise ArtifactStorageError(
                f"Artifact base path is not a directory: {self.base_directory}"
            ) from exc
        except OSError as exc:
            raise ArtifactStorageError(
                f"Could not create artifact base directory {self.base_directory}: {exc}"
            ) from exc
        if not self.base_directory.is_dir():
            raise ArtifactStorageError(
                f"Artifact base path is not a directory: {self.base_directory}"
            )

        run_directory = self.base_directory / run_id
        try:
            run_directory.mkdir(exist_ok=False)
        except FileExistsError as exc:
            raise ArtifactStorageError(
                f"Artifact run directory already exists: {run_directory}"
            ) from exc
        except OSError as exc:
            raise ArtifactStorageError(
                f"Could not create artifact run directory {run_directory}: {exc}"
            ) from exc

        owned = run_directory.resolve(strict=False)
        self._owned_directories.add(owned)
        return run_directory

    def write_json(
        self,
        run_directory: str | Path,
        filename: str,
        value: object,
    ) -> Path:
        """Write a formatted UTF-8 JSON artifact and return its path."""

        target = self._artifact_target(run_directory, filename)
        try:
            text = json.dumps(
                _to_serializable(value),
                allow_nan=False,
                ensure_ascii=False,
                indent=2,
            )
        except (TypeError, ValueError) as exc:
            raise ArtifactStorageError(
                f"Could not write JSON artifact {target}: {exc}"
            ) from exc
        return self._write_text_artifact(
            target,
            f"{text}\n",
            artifact_format="JSON",
        )

    def write_yaml(
        self,
        run_directory: str | Path,
        filename: str,
        value: object,
    ) -> Path:
        """Write a validated value as a UTF-8 YAML artifact."""

        target = self._artifact_target(run_directory, filename)
        try:
            text = yaml.safe_dump(
                _to_serializable(value),
                allow_unicode=True,
                sort_keys=False,
            )
        except (TypeError, ValueError, yaml.YAMLError) as exc:
            raise ArtifactStorageError(
                f"Could not write YAML artifact {target}: {exc}"
            ) from exc
        return self._write_text_artifact(
            target,
            text,
            artifact_format="YAML",
        )

    def _write_text_artifact(
        self,
        target: Path,
        text: str,
        *,
        artifact_format: str,
    ) -> Path:
        """Durably stage text before exclusive same-directory publication."""

        temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(temporary, target)
            temporary.unlink()
        except FileExistsError as exc:
            _remove_file_best_effort(temporary)
            raise ArtifactStorageError(
                f"Artifact already exists and will not be overwritten: {target}"
            ) from exc
        except OSError as exc:
            _remove_file_best_effort(temporary)
            raise ArtifactStorageError(
                f"Could not write {artifact_format} artifact {target}: {exc}"
            ) from exc
        except KeyboardInterrupt:
            _remove_file_best_effort(temporary)
            raise
        return target

    def cleanup_run_directory(self, run_directory: str | Path) -> bool:
        """Remove a partially initialized directory created by this store.

        Returns ``True`` when a directory was removed and ``False`` if it had
        already disappeared. A store never removes a directory it did not
        create during its own lifetime.
        """

        path = Path(run_directory)
        resolved = path.resolve(strict=False)
        self._assert_direct_child(resolved)
        if resolved not in self._owned_directories:
            raise ArtifactStorageError(
                f"Refusing to clean an unowned artifact directory: {path}"
            )

        try:
            if resolved.exists():
                shutil.rmtree(resolved)
                removed = True
            else:
                removed = False
        except OSError as exc:
            raise ArtifactStorageError(
                f"Could not clean partial artifact directory {path}: {exc}"
            ) from exc
        finally:
            self._owned_directories.discard(resolved)
        return removed

    def _artifact_target(
        self,
        run_directory: str | Path,
        filename: str,
    ) -> Path:
        """Validate an artifact target within an immediate run directory."""

        _validate_filename_component(filename)
        directory = Path(run_directory)
        resolved = directory.resolve(strict=False)
        self._assert_direct_child(resolved)
        if resolved not in self._owned_directories:
            raise ArtifactStorageError(
                f"Refusing to write into an unowned artifact directory: {directory}"
            )
        if not resolved.is_dir():
            raise ArtifactStorageError(
                f"Artifact run directory does not exist: {directory}"
            )
        return directory / filename

    def _assert_direct_child(self, resolved_directory: Path) -> None:
        """Ensure a run path cannot escape or equal the artifact root."""

        resolved_base = self.base_directory.resolve(strict=False)
        if (
            resolved_directory == resolved_base
            or resolved_directory.parent != resolved_base
        ):
            raise ArtifactStorageError(
                f"Artifact run directory must be directly below "
                f"{self.base_directory}: {resolved_directory}"
            )


# The concise public name is useful for applications that do not need to
# distinguish a future remote implementation.
ArtifactStore = LocalArtifactStore


def _validate_run_id_component(run_id: str) -> None:
    """Reject empty or path-like run IDs."""

    if (
        not run_id
        or run_id in {".", ".."}
        or Path(run_id).name != run_id
        or "/" in run_id
        or "\\" in run_id
    ):
        raise ArtifactStorageError(
            f"Run ID must be a non-empty filesystem-safe name: {run_id!r}"
        )


def _validate_filename_component(filename: str) -> None:
    """Reject artifact names capable of escaping a run directory."""

    if (
        not filename
        or filename in {".", ".."}
        or Path(filename).name != filename
        or "/" in filename
        or "\\" in filename
    ):
        raise ArtifactStorageError(
            f"Artifact filename must be a simple filename: {filename!r}"
        )


def _to_serializable(value: object) -> Any:
    """Convert common typed values into JSON/YAML-safe Python primitives."""

    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return model_dump(mode="json")
    if is_dataclass(value) and not isinstance(value, type):
        return _to_serializable(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _to_serializable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_to_serializable(item) for item in value]
    if isinstance(value, Enum):
        return _to_serializable(value.value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    return value


def _remove_file_best_effort(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


__all__ = ["ArtifactStore", "LocalArtifactStore", "generate_run_id"]
