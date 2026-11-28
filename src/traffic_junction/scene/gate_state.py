"""Relevant-gate selection and geometric state serialization."""

from __future__ import annotations

from traffic_junction.domain.models import GateState, SceneAssignment
from traffic_junction.scene.geometry import CompiledGate, SceneGeometry


class GateStateExtractor:
    """Emit one geometric record for each gate relevant to an assignment."""

    def __init__(self, geometry: SceneGeometry) -> None:
        self.geometry = geometry

    def extract(self, assignment: SceneAssignment) -> list[GateState]:
        gates, scope = self._relevant_gates(assignment)
        point = (assignment.representative_x, assignment.representative_y)
        rows: list[GateState] = []
        for gate in gates:
            measurement = self.geometry.measure_gate(point, gate)
            rows.append(
                GateState(
                    run_id=assignment.run_id,
                    frame_index=assignment.frame_index,
                    timestamp_s=assignment.timestamp_s,
                    track_id=assignment.track_id,
                    gate_id=gate.id,
                    signed_distance_px=measurement.signed_distance_px,
                    projection_fraction=measurement.projection_fraction,
                    within_segment_extent=measurement.within_segment_extent,
                    within_proximity_buffer=measurement.within_proximity_buffer,
                    side=measurement.side,
                    relevance_scope=scope,
                )
            )
        return rows

    def _relevant_gates(
        self,
        assignment: SceneAssignment,
    ) -> tuple[list[CompiledGate], str]:
        if assignment.lane_id is not None:
            gates = [
                gate
                for gate in self.geometry.gates
                if assignment.lane_id in gate.lane_ids
            ]
            if gates:
                return (sorted(gates, key=lambda gate: gate.id), "lane")
        if assignment.approach_id is not None:
            gates = [
                gate
                for gate in self.geometry.gates
                if gate.approach_id == assignment.approach_id
            ]
            if gates:
                return (sorted(gates, key=lambda gate: gate.id), "approach")
        gates = [
            gate
            for gate in self.geometry.gates
            if gate.approach_id is None and not gate.lane_ids
        ]
        return (sorted(gates, key=lambda gate: gate.id), "unscoped")


__all__ = ["GateStateExtractor"]
