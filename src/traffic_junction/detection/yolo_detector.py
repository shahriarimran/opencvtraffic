"""YOLO implementation of the canonical detector boundary."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Protocol, cast

from traffic_junction.config.models import DetectorConfiguration
from traffic_junction.detection.class_mapper import VehicleClassMapper
from traffic_junction.detection.yolo_result_adapter import YoloResultAdapter
from traffic_junction.domain.exceptions import DetectionError
from traffic_junction.domain.models import Detection, FrameContext

logger = logging.getLogger(__name__)


class PredictorLike(Protocol):
    """Minimal model surface used by the YOLO detector."""

    names: object

    def predict(
        self,
        source: object,
        *,
        conf: float,
        iou: float,
        device: str,
        verbose: bool,
    ) -> object:
        """Run one-frame inference."""


PredictorLoader = Callable[[str], PredictorLike]


class YoloDetector:
    """Load one YOLO predictor and emit only canonical detections."""

    def __init__(
        self,
        configuration: DetectorConfiguration,
        class_mapper: VehicleClassMapper,
        *,
        predictor: PredictorLike | None = None,
        predictor_loader: PredictorLoader | None = None,
    ) -> None:
        """Load the configured model once unless a predictor is injected."""

        self.configuration = configuration
        self._adapter = YoloResultAdapter(class_mapper)
        if predictor is not None:
            self._predictor = predictor
            return

        loader = predictor_loader or _load_ultralytics_predictor
        try:
            self._predictor = loader(configuration.model)
        except DetectionError:
            raise
        except Exception as exc:
            logger.error("YOLO model initialization failed: %s", exc)
            raise DetectionError(
                f"Could not load YOLO model {configuration.model!r}: {exc}"
            ) from exc
        logger.info("Initialized YOLO model %s on %s", configuration.model, configuration.device)

    def detect(self, frame: object, frame_context: FrameContext) -> list[Detection]:
        """Run one-frame inference and discard every vendor-specific object."""

        try:
            results = self._predictor.predict(
                source=frame,
                conf=self.configuration.confidence_threshold,
                iou=self.configuration.iou_threshold,
                device=self.configuration.device,
                verbose=False,
            )
            return self._adapter.adapt(
                results,
                frame_context,
                fallback_names=getattr(self._predictor, "names", None),
            )
        except DetectionError:
            raise
        except Exception as exc:
            logger.error(
                "YOLO inference failed at frame %s: %s",
                frame_context.frame_index,
                exc,
            )
            raise DetectionError(
                f"YOLO inference failed at frame {frame_context.frame_index}: {exc}"
            ) from exc


def _load_ultralytics_predictor(model_identifier: str) -> PredictorLike:
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise DetectionError(
            "Ultralytics is not installed; install the project dependencies before analysis."
        ) from exc
    try:
        return cast(PredictorLike, YOLO(model_identifier))
    except Exception as exc:
        raise DetectionError(
            f"Could not load YOLO model {model_identifier!r}: {exc}"
        ) from exc


__all__ = ["PredictorLike", "PredictorLoader", "YoloDetector"]
