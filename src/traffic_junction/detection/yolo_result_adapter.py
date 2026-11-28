"""Ultralytics-result translation into project-owned detection models."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from traffic_junction.detection.class_mapper import VehicleClassMapper
from traffic_junction.domain.models import BoundingBox, Detection, FrameContext


class YoloResultAdapter:
    """Contain all knowledge of Ultralytics result and box structures."""

    def __init__(self, class_mapper: VehicleClassMapper) -> None:
        """Configure canonical class translation."""

        self._class_mapper = class_mapper

    def adapt(
        self,
        raw_results: object,
        frame_context: FrameContext,
        *,
        fallback_names: object = None,
    ) -> list[Detection]:
        """Translate one frame's vendor results into canonical records."""

        detections: list[Detection] = []
        raw_detection_index = 0
        for result in _iter_results(raw_results):
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            coordinates = _to_list(getattr(boxes, "xyxy", []))
            confidences = _to_list(getattr(boxes, "conf", []))
            class_ids = _to_list(getattr(boxes, "cls", []))
            names = getattr(result, "names", None) or fallback_names

            for raw_box, raw_confidence, raw_class_id in zip(
                coordinates,
                confidences,
                class_ids,
                strict=False,
            ):
                detection_index = raw_detection_index
                raw_detection_index += 1
                parsed = _parse_detection(
                    raw_box,
                    raw_confidence,
                    raw_class_id,
                    names,
                    frame_context,
                )
                if parsed is None:
                    continue
                source_class_id, source_class_name, confidence, bbox = parsed
                vehicle_class = self._class_mapper.map(source_class_name)
                if vehicle_class is None:
                    continue
                try:
                    detections.append(
                        Detection(
                            run_id=frame_context.run_id,
                            frame_index=frame_context.frame_index,
                            timestamp_s=frame_context.timestamp_s,
                            detection_id=(
                                f"{frame_context.run_id}:"
                                f"{frame_context.frame_index}:"
                                f"{detection_index}"
                            ),
                            source_class_id=source_class_id,
                            source_class_name=source_class_name,
                            vehicle_class=vehicle_class,
                            confidence=confidence,
                            bbox=bbox,
                        )
                    )
                except ValidationError:
                    continue
        return detections


def _parse_detection(
    raw_box: object,
    raw_confidence: object,
    raw_class_id: object,
    names: object,
    frame_context: FrameContext,
) -> tuple[int, str, float, BoundingBox] | None:
    try:
        values = _to_list(raw_box)
        if len(values) != 4:
            return None
        coordinates = [float(value) for value in values]
        confidence = float(_scalar(raw_confidence))
        class_id_float = float(_scalar(raw_class_id))
    except (TypeError, ValueError, OverflowError):
        return None

    if (
        not all(math.isfinite(value) for value in coordinates)
        or not math.isfinite(confidence)
        or not 0 <= confidence <= 1
        or not math.isfinite(class_id_float)
        or class_id_float < 0
        or not class_id_float.is_integer()
    ):
        return None

    source_class_id = int(class_id_float)
    source_class_name = _class_name(names, source_class_id)
    if source_class_name is None:
        return None

    x1, y1, x2, y2 = coordinates
    try:
        clipped = BoundingBox.model_validate(
            {
                "x1": min(max(x1, 0.0), float(frame_context.width_px)),
                "y1": min(max(y1, 0.0), float(frame_context.height_px)),
                "x2": min(max(x2, 0.0), float(frame_context.width_px)),
                "y2": min(max(y2, 0.0), float(frame_context.height_px)),
            }
        )
    except ValidationError:
        return None
    return source_class_id, source_class_name, confidence, clipped


def _iter_results(raw_results: object) -> Iterable[object]:
    if raw_results is None:
        return ()
    if hasattr(raw_results, "boxes"):
        return (raw_results,)
    if isinstance(raw_results, Iterable) and not isinstance(
        raw_results,
        (str, bytes, Mapping),
    ):
        return raw_results
    return ()


def _to_list(value: object) -> list[Any]:
    current = value
    for method_name in ("detach", "cpu", "tolist"):
        method = getattr(current, method_name, None)
        if callable(method):
            current = method()
    if isinstance(current, list):
        return current
    if isinstance(current, tuple):
        return list(current)
    if isinstance(current, Sequence) and not isinstance(current, (str, bytes)):
        return list(current)
    return [current]


def _scalar(value: object) -> Any:
    converted = _to_list(value)
    if len(converted) != 1:
        raise ValueError("Expected one scalar value.")
    return converted[0]


def _class_name(names: object, source_class_id: int) -> str | None:
    value: object
    if isinstance(names, Mapping):
        value = names.get(source_class_id, names.get(str(source_class_id)))
    elif isinstance(names, Sequence) and not isinstance(names, (str, bytes)):
        value = names[source_class_id] if source_class_id < len(names) else None
    else:
        value = None
    return value.strip() if isinstance(value, str) and value.strip() else None


__all__ = ["YoloResultAdapter"]
