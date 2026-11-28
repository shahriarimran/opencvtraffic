"""Configuration, models, and processing for Stage 6 traffic aggregation."""

from traffic_junction.aggregation.configuration import (
    AggregationConfiguration,
    load_aggregation_configuration,
)
from traffic_junction.aggregation.interfaces import TrafficAggregator
from traffic_junction.aggregation.models import (
    AggregateStatistic,
    AggregationDiagnostic,
    AggregationResult,
    CrossingIntervalCount,
    HeadwayObservation,
    MovementDemand,
    ObservationWindow,
    PcuDemand,
    TravelTimeObservation,
)
from traffic_junction.aggregation.processor import AggregationProcessor

__all__ = [
    "AggregationConfiguration",
    "AggregationDiagnostic",
    "AggregationProcessor",
    "AggregationResult",
    "AggregateStatistic",
    "CrossingIntervalCount",
    "HeadwayObservation",
    "MovementDemand",
    "ObservationWindow",
    "PcuDemand",
    "TrafficAggregator",
    "TravelTimeObservation",
    "load_aggregation_configuration",
]
