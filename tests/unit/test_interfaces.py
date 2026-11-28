"""Import and signature smoke tests for future analytical boundaries."""

from traffic_junction.aggregation import TrafficAggregator
from traffic_junction.detection import Detector
from traffic_junction.engineering import CapacityMethod
from traffic_junction.events import EventExtractor
from traffic_junction.tracking import Tracker


def test_future_protocols_are_importable_without_concrete_implementations() -> None:
    assert Detector.__name__ == "Detector"
    assert Tracker.__name__ == "Tracker"
    assert EventExtractor.__name__ == "EventExtractor"
    assert TrafficAggregator.__name__ == "TrafficAggregator"
    assert CapacityMethod.__name__ == "CapacityMethod"
