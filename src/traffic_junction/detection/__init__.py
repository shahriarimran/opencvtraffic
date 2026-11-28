"""Canonical Stage 2 detection contracts and adapters."""

from traffic_junction.detection.class_mapper import VehicleClassMapper
from traffic_junction.detection.interfaces import Detector
from traffic_junction.detection.yolo_detector import YoloDetector
from traffic_junction.detection.yolo_result_adapter import YoloResultAdapter

__all__ = ["Detector", "VehicleClassMapper", "YoloDetector", "YoloResultAdapter"]
