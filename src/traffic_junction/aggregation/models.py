"""Canonical Stage 6 demand, temporal, PCU, and statistics models."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from traffic_junction.domain.enums import (
    CrossingDirection,
    MovementStatus,
    MovementType,
    VehicleClass,
)

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]
AGGREGATION_SCHEMA_VERSION = "1.0.0"


class AggregationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FlowRateBasis(StrEnum):
    COMPLETE_INTERVAL = "complete_interval"
    PARTIAL_INTERVAL_EXTRAPOLATED = "partial_interval_extrapolated"
    UNAVAILABLE = "unavailable"


class ObservationValidity(StrEnum):
    VALID = "valid"
    EXCLUDED = "excluded"


class AggregationDiagnosticReason(StrEnum):
    EVENT_TIME_OUT_OF_RANGE = "event_time_out_of_range"
    UNSORTED_EVENT_INPUT = "unsorted_event_input"
    DUPLICATE_EVENT_ID = "duplicate_event_id"
    UNKNOWN_VEHICLE_CLASS = "unknown_vehicle_class"
    MISSING_PCU_FACTOR = "missing_pcu_factor"
    NONPOSITIVE_HEADWAY = "nonpositive_headway"
    HEADWAY_BELOW_MINIMUM = "headway_below_minimum"
    HEADWAY_ABOVE_MAXIMUM = "headway_above_maximum"
    NONPOSITIVE_TRAVEL_TIME = "nonpositive_travel_time"
    TRAVEL_TIME_BELOW_MINIMUM = "travel_time_below_minimum"
    TRAVEL_TIME_ABOVE_MAXIMUM = "travel_time_above_maximum"
    INCOMPLETE_INTERVAL = "incomplete_interval"
    INSUFFICIENT_PHF_COVERAGE = "insufficient_phf_coverage"
    ZERO_PHF_DENOMINATOR = "zero_phf_denominator"
    UNKNOWN_MOVEMENT = "unknown_movement"
    UNCONFIGURED_MOVEMENT = "unconfigured_movement"
    PROHIBITED_MOVEMENT_EXCLUDED = "prohibited_movement_excluded"
    INCOMPLETE_MOVEMENT_EXCLUDED = "incomplete_movement_excluded"
    INSUFFICIENT_STATISTICS_SAMPLE = "insufficient_statistics_sample"
    PARTIAL_INTERVAL_EXTRAPOLATED = "partial_interval_extrapolated"


class ObservationWindow(AggregationModel):
    run_id: NonEmptyStr
    start_s: FiniteFloat = Field(ge=0)
    end_s: FiniteFloat = Field(gt=0)

    @model_validator(mode="after")
    def validate_extent(self) -> ObservationWindow:
        if self.end_s <= self.start_s:
            raise ValueError("Observation window end_s must exceed start_s.")
        return self


class CrossingIntervalCount(AggregationModel):
    run_id: NonEmptyStr
    interval_duration_s: int = Field(gt=0)
    interval_index: int = Field(ge=0)
    interval_start_s: FiniteFloat = Field(ge=0)
    interval_end_s: FiniteFloat = Field(gt=0)
    observed_start_s: FiniteFloat = Field(ge=0)
    observed_end_s: FiniteFloat = Field(ge=0)
    coverage_s: FiniteFloat = Field(ge=0)
    coverage_fraction: FiniteFloat = Field(ge=0, le=1)
    is_partial: bool
    aggregation_level: NonEmptyStr
    dimension_scope: NonEmptyStr
    gate_id: str | None = None
    approach_id: str | None = None
    lane_id: str | None = None
    crossing_direction: CrossingDirection | None = None
    vehicle_class: VehicleClass | None = None
    observed_count: int = Field(ge=0)
    composition_fraction: FiniteFloat | None = Field(default=None, ge=0, le=1)
    composition_percent: FiniteFloat | None = Field(default=None, ge=0, le=100)
    equivalent_flow_rate_veh_h: FiniteFloat | None = Field(default=None, ge=0)
    flow_rate_basis: FlowRateBasis
    aggregation_schema_version: NonEmptyStr = AGGREGATION_SCHEMA_VERSION


class MovementDemand(AggregationModel):
    run_id: NonEmptyStr
    interval_duration_s: int = Field(gt=0)
    interval_index: int = Field(ge=0)
    interval_start_s: FiniteFloat = Field(ge=0)
    interval_end_s: FiniteFloat = Field(gt=0)
    coverage_s: FiniteFloat = Field(ge=0)
    coverage_fraction: FiniteFloat = Field(ge=0, le=1)
    is_partial: bool
    movement_definition_id: str | None = None
    origin_zone_id: str | None = None
    destination_zone_id: str | None = None
    origin_approach_id: str | None = None
    destination_approach_id: str | None = None
    movement_type: MovementType
    vehicle_class: VehicleClass
    movement_status_scope: MovementStatus
    observed_count: int = Field(ge=0)
    composition_fraction: FiniteFloat | None = Field(default=None, ge=0, le=1)
    composition_percent: FiniteFloat | None = Field(default=None, ge=0, le=100)
    equivalent_flow_rate_veh_h: FiniteFloat | None = Field(default=None, ge=0)
    flow_rate_basis: FlowRateBasis
    aggregation_schema_version: NonEmptyStr = AGGREGATION_SCHEMA_VERSION


class HeadwayObservation(AggregationModel):
    run_id: NonEmptyStr
    stream_id: NonEmptyStr
    gate_id: NonEmptyStr
    approach_id: str | None = None
    lane_id: str | None = None
    crossing_direction: CrossingDirection
    leading_event_id: NonEmptyStr
    following_event_id: NonEmptyStr
    leading_track_id: NonEmptyStr
    following_track_id: NonEmptyStr
    leading_vehicle_class: VehicleClass
    following_vehicle_class: VehicleClass
    leading_time_s: FiniteFloat = Field(ge=0)
    following_time_s: FiniteFloat = Field(ge=0)
    headway_s: FiniteFloat
    interval_duration_s: int | None = Field(default=None, gt=0)
    interval_index: int | None = Field(default=None, ge=0)
    validity: ObservationValidity
    exclusion_reason: AggregationDiagnosticReason | None = None
    aggregation_schema_version: NonEmptyStr = AGGREGATION_SCHEMA_VERSION


class TravelTimeObservation(AggregationModel):
    run_id: NonEmptyStr
    movement_event_id: NonEmptyStr
    track_id: NonEmptyStr
    movement_definition_id: str | None = None
    origin_zone_id: str | None = None
    destination_zone_id: str | None = None
    movement_type: MovementType
    vehicle_class: VehicleClass
    start_time_s: FiniteFloat = Field(ge=0)
    end_time_s: FiniteFloat = Field(ge=0)
    travel_time_s: FiniteFloat
    validity: ObservationValidity
    exclusion_reason: AggregationDiagnosticReason | None = None
    aggregation_schema_version: NonEmptyStr = AGGREGATION_SCHEMA_VERSION


class PcuDemand(AggregationModel):
    run_id: NonEmptyStr
    grouping_type: NonEmptyStr
    dimension_scope: NonEmptyStr
    interval_duration_s: int | None = Field(default=None, gt=0)
    interval_index: int | None = Field(default=None, ge=0)
    gate_id: str | None = None
    lane_id: str | None = None
    approach_id: str | None = None
    movement_definition_id: str | None = None
    vehicle_class: VehicleClass
    vehicle_count: int = Field(ge=0)
    pcu_factor: FiniteFloat | None = Field(default=None, ge=0)
    pcu_contribution: FiniteFloat | None = Field(default=None, ge=0)
    truck_sensitivity_factor: FiniteFloat | None = Field(default=None, ge=0)
    truck_sensitivity_contribution: FiniteFloat | None = Field(default=None, ge=0)
    equivalent_flow_rate_pcu_h: FiniteFloat | None = Field(default=None, ge=0)
    excluded_from_pcu: bool
    exclusion_reason: str | None = None
    roadway_context: NonEmptyStr
    pcu_methodology_id: NonEmptyStr
    aggregation_schema_version: NonEmptyStr = AGGREGATION_SCHEMA_VERSION


class AggregateStatistic(AggregationModel):
    run_id: NonEmptyStr
    metric_name: NonEmptyStr
    unit: NonEmptyStr
    grouping_type: NonEmptyStr
    grouping_id: str | None = None
    vehicle_class: VehicleClass | None = None
    movement_type: MovementType | None = None
    interval_duration_s: int | None = Field(default=None, gt=0)
    sample_count: int = Field(ge=0)
    valid_count: int = Field(ge=0)
    excluded_count: int = Field(ge=0)
    mean: FiniteFloat | None = None
    median: FiniteFloat | None = None
    minimum: FiniteFloat | None = None
    maximum: FiniteFloat | None = None
    range_value: FiniteFloat | None = None
    variance: FiniteFloat | None = Field(default=None, ge=0)
    standard_deviation: FiniteFloat | None = Field(default=None, ge=0)
    first_quartile: FiniteFloat | None = None
    third_quartile: FiniteFloat | None = None
    interquartile_range: FiniteFloat | None = Field(default=None, ge=0)
    coefficient_of_variation: FiniteFloat | None = None
    statistic_methodology_version: NonEmptyStr = "population_inclusive_quartiles_v1"
    aggregation_schema_version: NonEmptyStr = AGGREGATION_SCHEMA_VERSION


class AggregationDiagnostic(AggregationModel):
    run_id: NonEmptyStr
    diagnostic_id: NonEmptyStr
    event_id: str | None = None
    interval_duration_s: int | None = Field(default=None, gt=0)
    interval_index: int | None = Field(default=None, ge=0)
    reason: AggregationDiagnosticReason
    severity: NonEmptyStr = "warning"
    details: dict[str, str | int | float | bool | None] = Field(
        default_factory=dict
    )
    aggregation_schema_version: NonEmptyStr = AGGREGATION_SCHEMA_VERSION


class PeakInterval(AggregationModel):
    metric: NonEmptyStr
    grouping_type: NonEmptyStr
    grouping_id: NonEmptyStr
    interval_duration_s: int = Field(gt=0)
    interval_start_s: FiniteFloat = Field(ge=0)
    interval_end_s: FiniteFloat = Field(gt=0)
    observed_count: int = Field(ge=0)
    equivalent_flow_rate: FiniteFloat | None = Field(default=None, ge=0)
    pcu_value: FiniteFloat | None = Field(default=None, ge=0)
    is_partial: bool
    engineering_period_eligible: bool


class PhfResult(AggregationModel):
    grouping_type: NonEmptyStr
    grouping_id: NonEmptyStr
    parent_interval_start_s: FiniteFloat | None = Field(default=None, ge=0)
    hourly_volume: FiniteFloat | None = Field(default=None, ge=0)
    maximum_15_minute_volume: FiniteFloat | None = Field(default=None, ge=0)
    phf: FiniteFloat | None = Field(default=None, ge=0, le=1)
    available: bool
    unavailable_reason: AggregationDiagnosticReason | None = None


@dataclass(slots=True)
class AggregationResult:
    interval_counts: list[CrossingIntervalCount] = field(default_factory=list)
    movement_demand: list[MovementDemand] = field(default_factory=list)
    headways: list[HeadwayObservation] = field(default_factory=list)
    travel_times: list[TravelTimeObservation] = field(default_factory=list)
    pcu_demand: list[PcuDemand] = field(default_factory=list)
    statistics: list[AggregateStatistic] = field(default_factory=list)
    diagnostics: list[AggregationDiagnostic] = field(default_factory=list)
    peaks: list[PeakInterval] = field(default_factory=list)
    phf: list[PhfResult] = field(default_factory=list)


__all__ = [
    "AGGREGATION_SCHEMA_VERSION",
    "AggregateStatistic",
    "AggregationDiagnostic",
    "AggregationDiagnosticReason",
    "AggregationResult",
    "CrossingIntervalCount",
    "FlowRateBasis",
    "HeadwayObservation",
    "MovementDemand",
    "ObservationValidity",
    "ObservationWindow",
    "PcuDemand",
    "PeakInterval",
    "PhfResult",
    "TravelTimeObservation",
]
