"""Deterministic tests for the vendor-isolating YOLO adapter."""

from __future__ import annotations

import math
from dataclasses import dataclass

import pytest

from traffic_junction.config.models import DetectorConfiguration
from traffic_junction.detection.class_mapper import VehicleClassMapper
from traffic_junction.detection.yolo_detector import YoloDetector
from traffic_junction.domain.enums import VehicleClass
from traffic_junction.domain.exceptions import DetectionError
from traffic_junction.domain.models import Detection, FrameContext


@dataclass
class FakeBoxes:
    xyxy: list[list[float]]
    conf: list[float]
    cls: list[float]


@dataclass
class FakeResult:
    boxes: FakeBoxes
    names: dict[int, str]


class FakePredictor:
    def __init__(self, results: object, *, error: Exception | None = None) -> None:
        self.results = results
        self.error = error
        self.names = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck", 0: "person"}
        self.calls: list[dict[str, object]] = []

    def predict(self, source: object, **kwargs: object) -> object:
        self.calls.append({"source": source, **kwargs})
        if self.error is not None:
            raise self.error
        return self.results


def detector_configuration() -> DetectorConfiguration:
    return DetectorConfiguration(
        type="yolo",
        model="local-model.pt",
        confidence_threshold=0.4,
        iou_threshold=0.5,
        device="cpu",
    )


def frame_context() -> FrameContext:
    return FrameContext(
        run_id="run-1",
        frame_index=4,
        timestamp_s=0.16,
        width_px=100,
        height_px=80,
    )


def result(
    boxes: list[list[float]],
    confidences: list[float],
    class_ids: list[float],
) -> list[FakeResult]:
    return [
        FakeResult(
            boxes=FakeBoxes(boxes, confidences, class_ids),
            names={2: "car", 3: "motorcycle", 5: "bus", 7: "truck", 0: "person"},
        )
    ]


def build_detector(predictor: FakePredictor) -> YoloDetector:
    return YoloDetector(
        detector_configuration(),
        VehicleClassMapper(
            {
                "car": "car",
                "motorcycle": "motorcycle",
                "bus": "bus",
                "truck": "truck",
            }
        ),
        predictor=predictor,
    )


def test_yolo_detector_returns_one_canonical_detection_with_confidence() -> None:
    predictor = FakePredictor(result([[1, 2, 30, 40]], [0.8765], [2]))
    detector = build_detector(predictor)
    frame = object()

    detections = detector.detect(frame, frame_context())

    assert len(detections) == 1
    detection = detections[0]
    assert isinstance(detection, Detection)
    assert detection.detection_id == "run-1:4:0"
    assert detection.source_class_id == 2
    assert detection.source_class_name == "car"
    assert detection.vehicle_class is VehicleClass.CAR
    assert detection.confidence == 0.8765
    assert detection.bbox.model_dump() == {
        "x1": 1.0,
        "y1": 2.0,
        "x2": 30.0,
        "y2": 40.0,
    }
    assert predictor.calls == [
        {
            "source": frame,
            "conf": 0.4,
            "iou": 0.5,
            "device": "cpu",
            "verbose": False,
        }
    ]


def test_yolo_detector_returns_multiple_detections() -> None:
    predictor = FakePredictor(
        result(
            [[1, 2, 30, 40], [40, 20, 80, 70]],
            [0.9, 0.7],
            [2, 7],
        )
    )

    detections = build_detector(predictor).detect(object(), frame_context())

    assert [item.vehicle_class for item in detections] == [
        VehicleClass.CAR,
        VehicleClass.TRUCK,
    ]
    assert [item.detection_id for item in detections] == ["run-1:4:0", "run-1:4:1"]


def test_yolo_detector_handles_empty_result() -> None:
    predictor = FakePredictor(result([], [], []))

    assert build_detector(predictor).detect(object(), frame_context()) == []


def test_yolo_detector_filters_unmapped_classes() -> None:
    predictor = FakePredictor(
        result(
            [[0, 0, 10, 10], [10, 10, 20, 20]],
            [0.9, 0.8],
            [0, 2],
        )
    )

    detections = build_detector(predictor).detect(object(), frame_context())

    assert len(detections) == 1
    assert detections[0].vehicle_class is VehicleClass.CAR
    assert detections[0].detection_id == "run-1:4:1"


def test_yolo_detector_clips_boxes_to_frame_boundaries() -> None:
    predictor = FakePredictor(result([[-5, -10, 130, 90]], [0.9], [5]))

    detection = build_detector(predictor).detect(object(), frame_context())[0]

    assert detection.bbox.model_dump() == {
        "x1": 0.0,
        "y1": 0.0,
        "x2": 100.0,
        "y2": 80.0,
    }


@pytest.mark.parametrize(
    "box",
    [
        [1, 1, 1, 10],
        [1, 1, 10, 1],
        [10, 1, 1, 10],
        [1, 10, 10, 1],
        [1, 2, 3],
        [1, 2, math.inf, 4],
    ],
)
def test_yolo_detector_discards_malformed_boxes(box: list[float]) -> None:
    predictor = FakePredictor(result([box], [0.9], [2]))

    assert build_detector(predictor).detect(object(), frame_context()) == []


def test_yolo_detector_wraps_model_loading_failure() -> None:
    def fail_loader(_: str) -> FakePredictor:
        raise RuntimeError("weights missing")

    with pytest.raises(DetectionError, match="weights missing"):
        YoloDetector(
            detector_configuration(),
            VehicleClassMapper({"car": "car"}),
            predictor_loader=fail_loader,
        )


def test_yolo_detector_wraps_inference_failure() -> None:
    predictor = FakePredictor([], error=RuntimeError("device unavailable"))

    with pytest.raises(DetectionError, match="frame 4"):
        build_detector(predictor).detect(object(), frame_context())


def test_yolo_detector_does_not_leak_vendor_objects() -> None:
    vendor_result = result([[1, 2, 3, 4]], [0.8], [2])
    detection = build_detector(FakePredictor(vendor_result)).detect(
        object(),
        frame_context(),
    )[0]
    serialized = detection.model_dump(mode="json")

    assert isinstance(serialized["bbox"], dict)
    assert "boxes" not in serialized
    assert all(not isinstance(value, (FakeBoxes, FakeResult)) for value in serialized.values())
