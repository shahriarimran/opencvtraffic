"""Deterministic Stage 6 aggregation over accepted canonical events."""

from __future__ import annotations

import hashlib
import json
import math
import statistics as py_statistics
from collections import Counter, defaultdict
from decimal import ROUND_FLOOR, Decimal

from traffic_junction.aggregation.configuration import AggregationConfiguration
from traffic_junction.aggregation.models import (
    AGGREGATION_SCHEMA_VERSION,
    AggregateStatistic,
    AggregationDiagnostic,
    AggregationDiagnosticReason,
    AggregationResult,
    CrossingIntervalCount,
    FlowRateBasis,
    HeadwayObservation,
    MovementDemand,
    ObservationValidity,
    ObservationWindow,
    PcuDemand,
    PeakInterval,
    PhfResult,
    TravelTimeObservation,
)
from traffic_junction.domain.enums import (
    CrossingDirection,
    EventAcceptance,
    MovementStatus,
    MovementType,
    VehicleClass,
)
from traffic_junction.domain.exceptions import TrafficJunctionError
from traffic_junction.domain.models import CrossingEvent, MovementEvent


class AggregationError(TrafficJunctionError):
    """Raised when Stage 6 cannot deterministically aggregate its inputs."""


def interval_index(event_time_s: float, duration_s: int) -> int:
    """Return a stable half-open run-relative interval index.

    Decimal conversion from the input's string form avoids binary drift at
    exact configured boundaries. No epsilon moves an event across a boundary.
    """

    if not math.isfinite(event_time_s) or event_time_s < 0:
        raise AggregationError("Event time must be finite and nonnegative.")
    if duration_s <= 0:
        raise AggregationError("Interval duration must be positive.")
    quotient = Decimal(str(event_time_s)) / Decimal(duration_s)
    return int(quotient.to_integral_value(rounding=ROUND_FLOOR))


def _id(prefix: str, *parts: object) -> str:
    payload = "|".join(str(part) for part in parts)
    return f"{prefix}_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]}"


class AggregationProcessor:
    """Shared online/offline Stage 6 processor with deterministic ordering."""

    def __init__(self, configuration: AggregationConfiguration) -> None:
        self.configuration = configuration
        self.reset()

    def reset(self) -> None:
        self._crossings: list[CrossingEvent] = []
        self._movements: list[MovementEvent] = []
        self._headways: list[HeadwayObservation] = []
        self._diagnostics: list[AggregationDiagnostic] = []
        self._last_stream_event: dict[str, CrossingEvent] = {}
        self._event_ids: set[str] = set()
        self._partial_interval_diagnostics: set[tuple[int, int]] = set()
        self._last_crossing_time = -1.0
        self._diagnostic_sequence = 0

    def process_crossing_event(self, event: CrossingEvent) -> None:
        if event.acceptance is not EventAcceptance.ACCEPTED:
            return
        if event.event_id in self._event_ids:
            self._diagnostics.append(
                self._diagnostic(
                    event.run_id,
                    AggregationDiagnosticReason.DUPLICATE_EVENT_ID,
                    event_id=event.event_id,
                )
            )
            return
        if event.event_timestamp_s < self._last_crossing_time:
            self._diagnostics.append(
                self._diagnostic(
                    event.run_id,
                    AggregationDiagnosticReason.UNSORTED_EVENT_INPUT,
                    event_id=event.event_id,
                )
            )
            raise AggregationError("Crossing events must be timestamp ordered.")
        self._last_crossing_time = event.event_timestamp_s
        self._event_ids.add(event.event_id)
        self._crossings.append(event)
        if self.configuration.headway.enabled:
            self._process_headway(event)

    def process_movement_event(self, event: MovementEvent) -> None:
        if event.event_id in self._event_ids:
            self._diagnostics.append(
                self._diagnostic(
                    event.run_id,
                    AggregationDiagnosticReason.DUPLICATE_EVENT_ID,
                    event_id=event.event_id,
                )
            )
            return
        self._event_ids.add(event.event_id)
        self._movements.append(event)

    def finalize(self, observation_window: ObservationWindow) -> AggregationResult:
        timed_events = [
            (event.event_timestamp_s, event.event_id)
            for event in self._crossings
        ] + [
            (event.event_timestamp_s, event.event_id)
            for event in self._movements
        ]
        for timestamp, event_id in timed_events:
            if not (
                observation_window.start_s
                <= timestamp
                < observation_window.end_s
            ):
                self._diagnostics.append(
                    self._diagnostic(
                        observation_window.run_id,
                        AggregationDiagnosticReason.EVENT_TIME_OUT_OF_RANGE,
                        event_id=event_id,
                        details={
                            "event_time_s": timestamp,
                            "window_end_s": observation_window.end_s,
                        },
                    )
                )
        crossings = [
            event
            for event in self._crossings
            if observation_window.start_s
            <= event.event_timestamp_s
            < observation_window.end_s
        ]
        movements = [
            event
            for event in self._movements
            if observation_window.start_s
            <= event.event_timestamp_s
            < observation_window.end_s
        ]
        headways = [
            item
            for item in self._headways
            if observation_window.start_s
            <= item.leading_time_s
            <= item.following_time_s
            < observation_window.end_s
        ]
        interval_counts = self._crossing_counts(crossings, observation_window)
        movement_demand = self._movement_demand(movements, observation_window)
        travel_times = self._travel_times(movements)
        pcu = self._pcu_demand(interval_counts, movement_demand)
        statistics = self._statistics(
            observation_window.run_id,
            interval_counts,
            headways,
            travel_times,
            pcu,
        )
        peaks = self._peaks(interval_counts, movement_demand, pcu)
        phf = self._phf(
            observation_window.run_id,
            observation_window,
            interval_counts,
            pcu,
        )
        return AggregationResult(
            interval_counts=interval_counts,
            movement_demand=movement_demand,
            headways=headways,
            travel_times=travel_times,
            pcu_demand=pcu,
            statistics=statistics,
            diagnostics=sorted(
                self._diagnostics,
                key=lambda item: (
                    item.reason.value,
                    item.event_id or "",
                    item.interval_duration_s or -1,
                    item.interval_index or -1,
                    json.dumps(
                        item.details,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                ),
            ),
            peaks=peaks,
            phf=phf,
        )

    def _process_headway(self, event: CrossingEvent) -> None:
        values: list[str] = []
        for field_name in self.configuration.headway.group_by:
            value = getattr(event, field_name)
            values.append(value.value if hasattr(value, "value") else str(value))
        stream_id = "|".join(values)
        previous = self._last_stream_event.get(stream_id)
        if previous is None:
            self._last_stream_event[stream_id] = event
            return
        headway = event.event_timestamp_s - previous.event_timestamp_s
        reason: AggregationDiagnosticReason | None = None
        if headway <= 0:
            reason = AggregationDiagnosticReason.NONPOSITIVE_HEADWAY
        elif headway < self.configuration.headway.minimum_headway_s:
            reason = AggregationDiagnosticReason.HEADWAY_BELOW_MINIMUM
        elif headway > self.configuration.headway.maximum_headway_s:
            reason = AggregationDiagnosticReason.HEADWAY_ABOVE_MAXIMUM
        observation = HeadwayObservation(
            run_id=event.run_id,
            stream_id=stream_id,
            gate_id=event.gate_id,
            approach_id=event.origin_approach_id,
            lane_id=event.lane_id,
            crossing_direction=event.crossing_direction,
            leading_event_id=previous.event_id,
            following_event_id=event.event_id,
            leading_track_id=previous.track_id,
            following_track_id=event.track_id,
            leading_vehicle_class=previous.vehicle_class,
            following_vehicle_class=event.vehicle_class,
            leading_time_s=previous.event_timestamp_s,
            following_time_s=event.event_timestamp_s,
            headway_s=headway,
            validity=(
                ObservationValidity.VALID
                if reason is None
                else ObservationValidity.EXCLUDED
            ),
            exclusion_reason=reason,
        )
        self._headways.append(observation)
        if reason is not None:
            self._diagnostics.append(
                self._diagnostic(
                    event.run_id,
                    reason,
                    event_id=event.event_id,
                    details={"headway_s": headway, "stream_id": stream_id},
                )
            )
        if (
            reason is not AggregationDiagnosticReason.HEADWAY_ABOVE_MAXIMUM
            or self.configuration.headway.reset_on_large_gap
        ):
            self._last_stream_event[stream_id] = event

    def _crossing_counts(
        self,
        events: list[CrossingEvent],
        window: ObservationWindow,
    ) -> list[CrossingIntervalCount]:
        output: list[CrossingIntervalCount] = []
        for duration in self.configuration.intervals.durations_s:
            by_interval: dict[int, Counter[tuple[str, str]]] = defaultdict(Counter)
            metadata: dict[tuple[int, str, str], dict[str, object]] = {}
            for event in events:
                index = interval_index(
                    event.event_timestamp_s - window.start_s, duration
                )
                dimensions = self._crossing_scopes(event)
                for level, scope, values in dimensions:
                    by_interval[index][(level, scope)] += 1
                    metadata[(index, level, scope)] = values
            interval_total = math.ceil(
                (window.end_s - window.start_s) / duration
            )
            indices = (
                range(interval_total)
                if self.configuration.intervals.include_empty_intervals
                else sorted(by_interval)
            )
            for index in indices:
                start, end, observed_start, observed_end, coverage, fraction = (
                    self._coverage(window, duration, index)
                )
                partial = fraction < 1.0
                if partial and not (
                    self.configuration.intervals.include_partial_final_interval
                ):
                    continue
                if partial:
                    self._record_partial_interval(
                        window.run_id, duration, index, fraction
                    )
                counts = by_interval.get(index, Counter())
                if not counts:
                    counts[("total", "total")] = 0
                    metadata[(index, "total", "total")] = {}
                for (level, scope), count in sorted(counts.items()):
                    values = metadata[(index, level, scope)]
                    gate_id = values.get("gate_id")
                    approach_id = values.get("approach_id")
                    lane_id = values.get("lane_id")
                    direction = values.get("crossing_direction")
                    vehicle_class = values.get("vehicle_class")
                    denominator = self._composition_denominator(
                        counts, level, scope
                    )
                    composition = (
                        count / denominator
                        if values.get("vehicle_class") is not None and denominator
                        else None
                    )
                    flow, basis = self._flow(count, duration, coverage, partial)
                    output.append(
                        CrossingIntervalCount(
                            run_id=window.run_id,
                            interval_duration_s=duration,
                            interval_index=index,
                            interval_start_s=start,
                            interval_end_s=end,
                            observed_start_s=observed_start,
                            observed_end_s=observed_end,
                            coverage_s=coverage,
                            coverage_fraction=fraction,
                            is_partial=partial,
                            aggregation_level=level,
                            dimension_scope=scope,
                            observed_count=count,
                            composition_fraction=composition,
                            composition_percent=(
                                100.0 * composition
                                if composition is not None
                                else None
                            ),
                            equivalent_flow_rate_veh_h=flow,
                            flow_rate_basis=basis,
                            gate_id=gate_id if isinstance(gate_id, str) else None,
                            approach_id=(
                                approach_id
                                if isinstance(approach_id, str)
                                else None
                            ),
                            lane_id=lane_id if isinstance(lane_id, str) else None,
                            crossing_direction=(
                                direction
                                if isinstance(direction, CrossingDirection)
                                else None
                            ),
                            vehicle_class=(
                                vehicle_class
                                if isinstance(vehicle_class, VehicleClass)
                                else None
                            ),
                        )
                    )
        return sorted(
            output,
            key=lambda item: (
                item.interval_duration_s,
                item.interval_index,
                item.aggregation_level,
                item.dimension_scope,
            ),
        )

    def _crossing_scopes(
        self, event: CrossingEvent
    ) -> list[tuple[str, str, dict[str, object]]]:
        dimensions = set(self.configuration.crossing_counts.dimensions)
        result: list[tuple[str, str, dict[str, object]]] = [
            ("total", "total", {})
        ]
        class_value = event.vehicle_class.value
        if "vehicle_class" in dimensions:
            result.append(
                (
                    "vehicle_class",
                    f"vehicle_class={class_value}",
                    {"vehicle_class": event.vehicle_class},
                )
            )
        bases: list[tuple[str, str, dict[str, object]]] = []
        if "gate" in dimensions:
            bases.append(("gate", event.gate_id, {"gate_id": event.gate_id}))
        if "approach" in dimensions:
            approach = event.origin_approach_id or "__unknown__"
            bases.append(
                ("approach", approach, {"approach_id": event.origin_approach_id})
            )
        if "lane" in dimensions:
            lane = event.lane_id or "__unknown__"
            bases.append(("lane", lane, {"lane_id": event.lane_id}))
        if "crossing_direction" in dimensions:
            direction = event.crossing_direction.value
            bases.append(
                (
                    "crossing_direction",
                    direction,
                    {"crossing_direction": event.crossing_direction},
                )
            )
        for level, identifier, values in bases:
            result.append((level, f"{level}={identifier}", values))
            if "vehicle_class" in dimensions:
                result.append(
                    (
                        f"{level}_vehicle_class",
                        f"{level}={identifier}|vehicle_class={class_value}",
                        {**values, "vehicle_class": event.vehicle_class},
                    )
                )
        if {"gate", "crossing_direction"} <= dimensions:
            base = (
                f"gate={event.gate_id}|direction={event.crossing_direction.value}"
            )
            values = {
                "gate_id": event.gate_id,
                "crossing_direction": event.crossing_direction,
            }
            result.append(("gate_direction", base, values))
            if "vehicle_class" in dimensions:
                result.append(
                    (
                        "gate_direction_vehicle_class",
                        f"{base}|vehicle_class={class_value}",
                        {**values, "vehicle_class": event.vehicle_class},
                    )
                )
        return result

    @staticmethod
    def _composition_denominator(
        counts: Counter[tuple[str, str]], level: str, scope: str
    ) -> int:
        if level == "vehicle_class":
            return counts[("total", "total")]
        if not level.endswith("_vehicle_class"):
            return 0
        base_level = level.removesuffix("_vehicle_class")
        base_scope = scope.rsplit("|vehicle_class=", 1)[0]
        return counts[(base_level, base_scope)]

    def _movement_demand(
        self,
        events: list[MovementEvent],
        window: ObservationWindow,
    ) -> list[MovementDemand]:
        output: list[MovementDemand] = []
        eligible: list[MovementEvent] = []
        for event in events:
            if event.movement_status is MovementStatus.COMPLETE:
                if (
                    event.movement_type is MovementType.UNKNOWN
                    and not self.configuration.movement_counts.include_unknown
                ):
                    self._diagnostics.append(
                        self._diagnostic(
                            event.run_id,
                            AggregationDiagnosticReason.UNKNOWN_MOVEMENT,
                            event_id=event.event_id,
                        )
                    )
                    continue
                eligible.append(event)
            elif (
                event.movement_status is MovementStatus.UNCONFIGURED
                and self.configuration.movement_counts.include_unconfigured
            ):
                eligible.append(event)
                self._diagnostics.append(
                    self._diagnostic(
                        event.run_id,
                        AggregationDiagnosticReason.UNCONFIGURED_MOVEMENT,
                        event_id=event.event_id,
                    )
                )
            elif event.movement_status is MovementStatus.PROHIBITED:
                self._diagnostics.append(
                    self._diagnostic(
                        event.run_id,
                        AggregationDiagnosticReason.PROHIBITED_MOVEMENT_EXCLUDED,
                        event_id=event.event_id,
                    )
                )
            else:
                self._diagnostics.append(
                    self._diagnostic(
                        event.run_id,
                        AggregationDiagnosticReason.INCOMPLETE_MOVEMENT_EXCLUDED,
                        event_id=event.event_id,
                        details={"status": event.movement_status.value},
                    )
                )
        for duration in self.configuration.intervals.durations_s:
            counts: Counter[tuple[int, tuple[object, ...]]] = Counter()
            samples: dict[tuple[int, tuple[object, ...]], MovementEvent] = {}
            denominators: Counter[tuple[int, str]] = Counter()
            for event in eligible:
                index = interval_index(
                    event.event_timestamp_s - window.start_s, duration
                )
                group: tuple[object, ...] = (
                    event.movement_definition_id,
                    event.origin_zone_id,
                    event.destination_zone_id,
                    event.origin_approach_id,
                    event.destination_approach_id,
                    event.movement_type,
                    event.vehicle_class,
                    event.movement_status,
                )
                counts[(index, group)] += 1
                samples[(index, group)] = event
                denominators[(index, self._movement_scope(event))] += 1
            for (index, group), count in sorted(
                counts.items(), key=lambda item: (item[0][0], str(item[0][1]))
            ):
                event = samples[(index, group)]
                start, end, _, _, coverage, fraction = self._coverage(
                    window, duration, index
                )
                partial = fraction < 1.0
                if partial:
                    self._record_partial_interval(
                        window.run_id, duration, index, fraction
                    )
                if (
                    partial
                    and not self.configuration.intervals.include_partial_final_interval
                ):
                    continue
                flow, basis = self._flow(count, duration, coverage, partial)
                denominator = denominators[(index, self._movement_scope(event))]
                composition = count / denominator if denominator else None
                output.append(
                    MovementDemand(
                        run_id=window.run_id,
                        interval_duration_s=duration,
                        interval_index=index,
                        interval_start_s=start,
                        interval_end_s=end,
                        coverage_s=coverage,
                        coverage_fraction=fraction,
                        is_partial=partial,
                        movement_definition_id=event.movement_definition_id,
                        origin_zone_id=event.origin_zone_id,
                        destination_zone_id=event.destination_zone_id,
                        origin_approach_id=event.origin_approach_id,
                        destination_approach_id=event.destination_approach_id,
                        movement_type=event.movement_type,
                        vehicle_class=event.vehicle_class,
                        movement_status_scope=event.movement_status,
                        observed_count=count,
                        composition_fraction=composition,
                        composition_percent=(
                            composition * 100 if composition is not None else None
                        ),
                        equivalent_flow_rate_veh_h=flow,
                        flow_rate_basis=basis,
                    )
                )
        return output

    def _record_partial_interval(
        self,
        run_id: str,
        duration: int,
        index: int,
        coverage_fraction: float,
    ) -> None:
        key = (duration, index)
        if key in self._partial_interval_diagnostics:
            return
        self._partial_interval_diagnostics.add(key)
        self._diagnostics.append(
            self._diagnostic(
                run_id,
                AggregationDiagnosticReason.INCOMPLETE_INTERVAL,
                interval_duration_s=duration,
                interval_index=index,
                details={"coverage_fraction": coverage_fraction},
            )
        )

    @staticmethod
    def _movement_scope(event: MovementEvent) -> str:
        return (
            event.movement_definition_id
            or f"{event.origin_zone_id or '__unknown__'}"
            f"->{event.destination_zone_id or '__unknown__'}"
        )

    def _travel_times(
        self, events: list[MovementEvent]
    ) -> list[TravelTimeObservation]:
        if not self.configuration.travel_time.enabled:
            return []
        output: list[TravelTimeObservation] = []
        for event in events:
            eligible_status = event.movement_status is MovementStatus.COMPLETE or (
                not self.configuration.travel_time.include_only_complete_movements
                and event.movement_status is MovementStatus.UNCONFIGURED
            )
            if not eligible_status:
                continue
            travel_time = event.travel_time_s
            if (
                travel_time is None
                or not math.isfinite(travel_time)
                or travel_time <= 0
            ):
                reason = AggregationDiagnosticReason.NONPOSITIVE_TRAVEL_TIME
            elif travel_time < self.configuration.travel_time.minimum_travel_time_s:
                reason = AggregationDiagnosticReason.TRAVEL_TIME_BELOW_MINIMUM
            elif travel_time > self.configuration.travel_time.maximum_travel_time_s:
                reason = AggregationDiagnosticReason.TRAVEL_TIME_ABOVE_MAXIMUM
            else:
                reason = None
            start = event.started_timestamp_s
            if start is None:
                start = event.event_timestamp_s - (travel_time or 0)
            output.append(
                TravelTimeObservation(
                    run_id=event.run_id,
                    movement_event_id=event.event_id,
                    track_id=event.track_id,
                    movement_definition_id=event.movement_definition_id,
                    origin_zone_id=event.origin_zone_id,
                    destination_zone_id=event.destination_zone_id,
                    movement_type=event.movement_type,
                    vehicle_class=event.vehicle_class,
                    start_time_s=max(0.0, start),
                    end_time_s=event.event_timestamp_s,
                    travel_time_s=travel_time or 0.0,
                    validity=(
                        ObservationValidity.VALID
                        if reason is None
                        else ObservationValidity.EXCLUDED
                    ),
                    exclusion_reason=reason,
                )
            )
            if reason is not None:
                self._diagnostics.append(
                    self._diagnostic(
                        event.run_id,
                        reason,
                        event_id=event.event_id,
                        details={"travel_time_s": travel_time},
                    )
                )
        return output

    def _pcu_demand(
        self,
        intervals: list[CrossingIntervalCount],
        movements: list[MovementDemand],
    ) -> list[PcuDemand]:
        if not self.configuration.pcu.enabled:
            return []
        output: list[PcuDemand] = []
        for interval_row in intervals:
            if interval_row.vehicle_class is None:
                continue
            output.append(
                self._pcu_row(
                    run_id=interval_row.run_id,
                    grouping_type=f"crossing:{interval_row.aggregation_level}",
                    dimension_scope=interval_row.dimension_scope,
                    interval_duration_s=interval_row.interval_duration_s,
                    interval_index=interval_row.interval_index,
                    gate_id=interval_row.gate_id,
                    lane_id=interval_row.lane_id,
                    approach_id=interval_row.approach_id,
                    movement_definition_id=None,
                    vehicle_class=interval_row.vehicle_class,
                    vehicle_count=interval_row.observed_count,
                    coverage_s=interval_row.coverage_s,
                    partial=interval_row.is_partial,
                )
            )
        for movement_row in movements:
            scope = (
                movement_row.movement_definition_id
                or (
                    f"{movement_row.origin_zone_id}"
                    f"->{movement_row.destination_zone_id}"
                )
            )
            output.append(
                self._pcu_row(
                    run_id=movement_row.run_id,
                    grouping_type="movement",
                    dimension_scope=scope,
                    interval_duration_s=movement_row.interval_duration_s,
                    interval_index=movement_row.interval_index,
                    gate_id=None,
                    lane_id=None,
                    approach_id=movement_row.origin_approach_id,
                    movement_definition_id=movement_row.movement_definition_id,
                    vehicle_class=movement_row.vehicle_class,
                    vehicle_count=movement_row.observed_count,
                    coverage_s=movement_row.coverage_s,
                    partial=movement_row.is_partial,
                )
            )
        return output

    def _pcu_row(
        self,
        *,
        run_id: str,
        grouping_type: str,
        dimension_scope: str,
        interval_duration_s: int,
        interval_index: int,
        gate_id: str | None,
        lane_id: str | None,
        approach_id: str | None,
        movement_definition_id: str | None,
        vehicle_class: VehicleClass,
        vehicle_count: int,
        coverage_s: float,
        partial: bool,
    ) -> PcuDemand:
        factor = self.configuration.pcu.factors.get(vehicle_class)
        excluded = factor is None
        if excluded and self.configuration.pcu.unknown_class_policy == "error":
            raise AggregationError(
                f"No PCU factor configured for {vehicle_class.value}."
            )
        if excluded:
            self._diagnostics.append(
                self._diagnostic(
                    run_id,
                    AggregationDiagnosticReason.MISSING_PCU_FACTOR,
                    interval_duration_s=interval_duration_s,
                    interval_index=interval_index,
                    details={"vehicle_class": vehicle_class.value},
                )
            )
        contribution = vehicle_count * factor if factor is not None else None
        sensitivity_factor = (
            self.configuration.pcu.truck_sensitivity_factor
            if vehicle_class is VehicleClass.TRUCK
            else factor
        )
        sensitivity = (
            vehicle_count * sensitivity_factor
            if sensitivity_factor is not None
            else None
        )
        equivalent = None
        if contribution is not None:
            denominator = (
                coverage_s if partial else float(interval_duration_s)
            )
            if denominator > 0 and (
                not partial
                or self.configuration.intervals.extrapolate_partial_intervals
            ):
                equivalent = contribution * 3600.0 / denominator
        return PcuDemand(
            run_id=run_id,
            grouping_type=grouping_type,
            dimension_scope=dimension_scope,
            interval_duration_s=interval_duration_s,
            interval_index=interval_index,
            gate_id=gate_id,
            lane_id=lane_id,
            approach_id=approach_id,
            movement_definition_id=movement_definition_id,
            vehicle_class=vehicle_class,
            vehicle_count=vehicle_count,
            pcu_factor=factor,
            pcu_contribution=contribution,
            truck_sensitivity_factor=sensitivity_factor,
            truck_sensitivity_contribution=sensitivity,
            equivalent_flow_rate_pcu_h=equivalent,
            excluded_from_pcu=excluded,
            exclusion_reason="missing_pcu_factor" if excluded else None,
            roadway_context=self.configuration.pcu.roadway_context,
            pcu_methodology_id=self.configuration.pcu.methodology_id,
        )

    def _statistics(
        self,
        run_id: str,
        intervals: list[CrossingIntervalCount],
        headways: list[HeadwayObservation],
        travel_times: list[TravelTimeObservation],
        pcu: list[PcuDemand],
    ) -> list[AggregateStatistic]:
        if not self.configuration.statistics.enabled:
            return []
        output: list[AggregateStatistic] = []
        output.append(
            self._statistic(
                run_id,
                "time_headway",
                "s",
                "run_total",
                None,
                [item.headway_s for item in headways],
                [
                    item.validity is ObservationValidity.VALID
                    for item in headways
                ],
            )
        )
        output.append(
            self._statistic(
                run_id,
                "movement_travel_time",
                "s",
                "run_total",
                None,
                [item.travel_time_s for item in travel_times],
                [
                    item.validity is ObservationValidity.VALID
                    for item in travel_times
                ],
            )
        )
        for duration in self.configuration.intervals.durations_s:
            totals = [
                item
                for item in intervals
                if item.interval_duration_s == duration
                and item.aggregation_level == "total"
            ]
            output.append(
                self._statistic(
                    run_id,
                    "interval_event_count",
                    "vehicles",
                    "run_total",
                    None,
                    [float(item.observed_count) for item in totals],
                    [True] * len(totals),
                    interval_duration_s=duration,
                )
            )
            flow_values = [
                item.equivalent_flow_rate_veh_h
                for item in totals
                if item.equivalent_flow_rate_veh_h is not None
            ]
            output.append(
                self._statistic(
                    run_id,
                    "equivalent_hourly_flow",
                    "veh/h",
                    "run_total",
                    None,
                    [float(value) for value in flow_values],
                    [True] * len(flow_values),
                    interval_duration_s=duration,
                )
            )
            pcu_by_interval: defaultdict[int, float] = defaultdict(float)
            for row in pcu:
                if (
                    row.interval_duration_s == duration
                    and row.grouping_type == "crossing:vehicle_class"
                    and row.pcu_contribution is not None
                ):
                    assert row.interval_index is not None
                    pcu_by_interval[row.interval_index] += row.pcu_contribution
            output.append(
                self._statistic(
                    run_id,
                    "pcu_demand",
                    "PCU",
                    "run_total",
                    None,
                    list(pcu_by_interval.values()),
                    [True] * len(pcu_by_interval),
                    interval_duration_s=duration,
                )
            )
        return output

    def _statistic(
        self,
        run_id: str,
        metric_name: str,
        unit: str,
        grouping_type: str,
        grouping_id: str | None,
        values: list[float],
        valid_flags: list[bool],
        *,
        interval_duration_s: int | None = None,
    ) -> AggregateStatistic:
        valid = [
            value for value, is_valid in zip(values, valid_flags, strict=True) if is_valid
        ]
        excluded = len(values) - len(valid)
        minimum_sample = self.configuration.statistics.minimum_sample_size
        if len(valid) < minimum_sample:
            self._diagnostics.append(
                self._diagnostic(
                    run_id,
                    AggregationDiagnosticReason.INSUFFICIENT_STATISTICS_SAMPLE,
                    interval_duration_s=interval_duration_s,
                    details={"metric": metric_name, "valid_count": len(valid)},
                )
            )
            return AggregateStatistic(
                run_id=run_id,
                metric_name=metric_name,
                unit=unit,
                grouping_type=grouping_type,
                grouping_id=grouping_id,
                interval_duration_s=interval_duration_s,
                sample_count=len(values),
                valid_count=len(valid),
                excluded_count=excluded,
            )
        mean = py_statistics.fmean(valid)
        median = py_statistics.median(valid)
        minimum = min(valid)
        maximum = max(valid)
        variance = (
            py_statistics.pvariance(valid)
            if self.configuration.statistics.calculate_variance
            else None
        )
        standard_deviation = (
            math.sqrt(variance)
            if variance is not None
            and self.configuration.statistics.calculate_standard_deviation
            else None
        )
        q1: float | None = None
        q3: float | None = None
        if self.configuration.statistics.calculate_quartiles:
            if len(valid) == 1:
                q1 = q3 = valid[0]
            else:
                q1, _, q3 = py_statistics.quantiles(
                    valid, n=4, method="inclusive"
                )
        cv = (
            standard_deviation / mean
            if self.configuration.statistics.calculate_coefficient_of_variation
            and standard_deviation is not None
            and not math.isclose(mean, 0.0, abs_tol=1e-15)
            else None
        )
        return AggregateStatistic(
            run_id=run_id,
            metric_name=metric_name,
            unit=unit,
            grouping_type=grouping_type,
            grouping_id=grouping_id,
            interval_duration_s=interval_duration_s,
            sample_count=len(values),
            valid_count=len(valid),
            excluded_count=excluded,
            mean=mean,
            median=median,
            minimum=minimum,
            maximum=maximum,
            range_value=maximum - minimum,
            variance=variance,
            standard_deviation=standard_deviation,
            first_quartile=q1,
            third_quartile=q3,
            interquartile_range=(q3 - q1 if q1 is not None and q3 is not None else None),
            coefficient_of_variation=cv,
        )

    def _peaks(
        self,
        intervals: list[CrossingIntervalCount],
        movements: list[MovementDemand],
        pcu: list[PcuDemand],
    ) -> list[PeakInterval]:
        candidates: defaultdict[
            tuple[str, str, str, int], list[tuple[float, int, float | None, bool, float, float]]
        ] = defaultdict(list)
        for interval_row in intervals:
            if interval_row.aggregation_level not in {
                "total",
                "approach",
                "lane",
                "gate",
            }:
                continue
            candidates[
                (
                    "vehicle_count",
                    interval_row.aggregation_level,
                    interval_row.dimension_scope,
                    interval_row.interval_duration_s,
                )
            ].append(
                (
                    float(interval_row.observed_count),
                    interval_row.observed_count,
                    interval_row.equivalent_flow_rate_veh_h,
                    interval_row.is_partial,
                    interval_row.interval_start_s,
                    interval_row.interval_end_s,
                )
            )
        for movement_row in movements:
            group = movement_row.movement_definition_id or (
                f"{movement_row.origin_zone_id}"
                f"->{movement_row.destination_zone_id}"
            )
            candidates[
                (
                    "movement_count",
                    "movement",
                    group,
                    movement_row.interval_duration_s,
                )
            ].append(
                (
                    float(movement_row.observed_count),
                    movement_row.observed_count,
                    movement_row.equivalent_flow_rate_veh_h,
                    movement_row.is_partial,
                    movement_row.interval_start_s,
                    movement_row.interval_end_s,
                )
            )
        pcu_groups: defaultdict[tuple[int, int], float] = defaultdict(float)
        interval_lookup: dict[tuple[int, int], CrossingIntervalCount] = {}
        for pcu_row in pcu:
            if (
                pcu_row.grouping_type == "crossing:vehicle_class"
                and pcu_row.pcu_contribution is not None
                and pcu_row.interval_duration_s is not None
                and pcu_row.interval_index is not None
            ):
                pcu_groups[
                    (pcu_row.interval_duration_s, pcu_row.interval_index)
                ] += (
                    pcu_row.pcu_contribution
                )
        for interval_row in intervals:
            if interval_row.aggregation_level == "total":
                interval_lookup[
                    (
                        interval_row.interval_duration_s,
                        interval_row.interval_index,
                    )
                ] = interval_row
        for key, value in pcu_groups.items():
            row = interval_lookup[key]
            candidates[("pcu_total", "total", "total", key[0])].append(
                (
                    value,
                    row.observed_count,
                    None,
                    row.is_partial,
                    row.interval_start_s,
                    row.interval_end_s,
                )
            )
        output: list[PeakInterval] = []
        for (metric, grouping, group_id, duration), values in sorted(
            candidates.items()
        ):
            complete = [item for item in values if not item[3]]
            pool = complete or values
            selected = sorted(pool, key=lambda item: (-item[0], item[4], group_id))[0]
            output.append(
                PeakInterval(
                    metric=metric,
                    grouping_type=grouping,
                    grouping_id=group_id,
                    interval_duration_s=duration,
                    interval_start_s=selected[4],
                    interval_end_s=selected[5],
                    observed_count=selected[1],
                    equivalent_flow_rate=selected[2],
                    pcu_value=selected[0] if metric == "pcu_total" else None,
                    is_partial=selected[3],
                    engineering_period_eligible=not selected[3],
                )
            )
        return output

    def _phf(
        self,
        run_id: str,
        window: ObservationWindow,
        intervals: list[CrossingIntervalCount],
        pcu: list[PcuDemand],
    ) -> list[PhfResult]:
        total_900 = {
            row.interval_index: row
            for row in intervals
            if row.interval_duration_s == 900 and row.aggregation_level == "total"
        }
        total_3600 = {
            row.interval_index: row
            for row in intervals
            if row.interval_duration_s == 3600 and row.aggregation_level == "total"
        }
        configured_durations = set(self.configuration.intervals.durations_s)
        complete_hour_count = math.floor(
            (window.end_s - window.start_s) / 3600
        )
        if (
            complete_hour_count == 0
            or not {900, 3600} <= configured_durations
        ):
            reason = AggregationDiagnosticReason.INSUFFICIENT_PHF_COVERAGE
            self._diagnostics.append(self._diagnostic(run_id, reason))
            unavailable_results = [
                PhfResult(
                    grouping_type="total",
                    grouping_id="total",
                    available=False,
                    unavailable_reason=reason,
                )
            ]
            if self.configuration.pcu.calculate_pcu_phf:
                unavailable_results.append(
                    PhfResult(
                        grouping_type="pcu_total",
                        grouping_id="total",
                        available=False,
                        unavailable_reason=reason,
                    )
                )
            return unavailable_results
        results: list[PhfResult] = []
        for hour_index in range(complete_hour_count):
            hour = total_3600.get(hour_index)
            hourly_count = hour.observed_count if hour is not None else 0
            hour_start = window.start_s + hour_index * 3600
            vehicle_quarter_indices = range(
                hour_index * 4, hour_index * 4 + 4
            )
            vehicle_quarter_counts = [
                (
                    total_900[index].observed_count
                    if index in total_900
                    else 0
                )
                for index in vehicle_quarter_indices
            ]
            vehicle_maximum = max(vehicle_quarter_counts)
            if vehicle_maximum == 0:
                phf_reason: AggregationDiagnosticReason | None = (
                    AggregationDiagnosticReason.ZERO_PHF_DENOMINATOR
                )
                value = None
                self._diagnostics.append(
                    self._diagnostic(
                        run_id,
                        AggregationDiagnosticReason.ZERO_PHF_DENOMINATOR,
                        interval_duration_s=3600,
                        interval_index=hour_index,
                    )
                )
            else:
                phf_reason = None
                value = hourly_count / (4.0 * vehicle_maximum)
            results.append(
                PhfResult(
                    grouping_type="total",
                    grouping_id="total",
                    parent_interval_start_s=hour_start,
                    hourly_volume=float(hourly_count),
                    maximum_15_minute_volume=float(vehicle_maximum),
                    phf=value,
                    available=value is not None,
                    unavailable_reason=phf_reason,
                )
            )
        if self.configuration.pcu.calculate_pcu_phf:
            pcu_totals: defaultdict[tuple[int, int], float] = defaultdict(float)
            for row in pcu:
                if (
                    row.grouping_type == "crossing:vehicle_class"
                    and row.interval_duration_s in {900, 3600}
                    and row.interval_index is not None
                    and row.pcu_contribution is not None
                ):
                    pcu_totals[
                        (row.interval_duration_s, row.interval_index)
                    ] += row.pcu_contribution
            for hour_index in range(complete_hour_count):
                pcu_quarter_indices = list(
                    range(hour_index * 4, hour_index * 4 + 4)
                )
                hourly = pcu_totals.get((3600, hour_index), 0.0)
                pcu_quarters = [
                    pcu_totals.get((900, index), 0.0)
                    for index in pcu_quarter_indices
                ]
                pcu_maximum = max(pcu_quarters) if pcu_quarters else 0.0
                pcu_reason = (
                    AggregationDiagnosticReason.ZERO_PHF_DENOMINATOR
                    if pcu_maximum == 0
                    else None
                )
                pcu_value = (
                    hourly / (4.0 * pcu_maximum)
                    if pcu_reason is None
                    else None
                )
                if pcu_reason is not None:
                    self._diagnostics.append(
                        self._diagnostic(
                            run_id,
                            pcu_reason,
                            interval_duration_s=3600,
                            interval_index=hour_index,
                            details={"metric": "pcu_total"},
                        )
                    )
                results.append(
                    PhfResult(
                        grouping_type="pcu_total",
                        grouping_id="total",
                        parent_interval_start_s=(
                            window.start_s + hour_index * 3600
                        ),
                        hourly_volume=hourly,
                        maximum_15_minute_volume=pcu_maximum,
                        phf=pcu_value,
                        available=pcu_value is not None,
                        unavailable_reason=pcu_reason,
                    )
                )
        return results

    def _flow(
        self, count: int, duration: int, coverage: float, partial: bool
    ) -> tuple[float | None, FlowRateBasis]:
        if not self.configuration.intervals.calculate_equivalent_hourly_flow:
            return None, FlowRateBasis.UNAVAILABLE
        if not partial:
            return count * 3600.0 / duration, FlowRateBasis.COMPLETE_INTERVAL
        if (
            self.configuration.intervals.extrapolate_partial_intervals
            and coverage > 0
        ):
            return (
                count * 3600.0 / coverage,
                FlowRateBasis.PARTIAL_INTERVAL_EXTRAPOLATED,
            )
        return None, FlowRateBasis.UNAVAILABLE

    @staticmethod
    def _coverage(
        window: ObservationWindow, duration: int, index: int
    ) -> tuple[float, float, float, float, float, float]:
        start = window.start_s + float(index * duration)
        end = window.start_s + float((index + 1) * duration)
        observed_start = max(window.start_s, start)
        observed_end = min(window.end_s, end)
        coverage = max(0.0, observed_end - observed_start)
        return (
            start,
            end,
            observed_start,
            observed_end,
            coverage,
            min(1.0, coverage / duration),
        )

    def _diagnostic(
        self,
        run_id: str,
        reason: AggregationDiagnosticReason,
        *,
        event_id: str | None = None,
        interval_duration_s: int | None = None,
        interval_index: int | None = None,
        details: dict[str, str | int | float | bool | None] | None = None,
    ) -> AggregationDiagnostic:
        self._diagnostic_sequence += 1
        return AggregationDiagnostic(
            run_id=run_id,
            diagnostic_id=_id(
                "aggregation_diagnostic",
                run_id,
                reason.value,
                event_id,
                interval_duration_s,
                interval_index,
                self._diagnostic_sequence,
            ),
            event_id=event_id,
            interval_duration_s=interval_duration_s,
            interval_index=interval_index,
            reason=reason,
            details=details or {},
            aggregation_schema_version=AGGREGATION_SCHEMA_VERSION,
        )


__all__ = ["AggregationError", "AggregationProcessor", "interval_index"]
