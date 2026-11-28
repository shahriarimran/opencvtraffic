"""Source-detector label mapping into the canonical vehicle taxonomy."""

from __future__ import annotations

from collections.abc import Mapping

from traffic_junction.domain.enums import VehicleClass
from traffic_junction.domain.exceptions import ConfigurationError


class VehicleClassMapper:
    """Map configured source class names and exclude unmapped objects."""

    def __init__(self, source_mapping: Mapping[str, str]) -> None:
        """Validate and retain an exact, case-sensitive source mapping."""

        mapping: dict[str, VehicleClass] = {}
        for source_name, canonical_name in source_mapping.items():
            source = source_name.strip()
            target = canonical_name.strip()
            if not source:
                raise ConfigurationError("Vehicle class source names must be non-empty.")
            try:
                mapping[source] = VehicleClass(target)
            except ValueError as exc:
                allowed = ", ".join(vehicle_class.value for vehicle_class in VehicleClass)
                raise ConfigurationError(
                    f"Invalid canonical vehicle class {target!r} for source class "
                    f"{source!r}. Expected one of: {allowed}."
                ) from exc
        self._mapping = mapping

    def map(self, source_class_name: str) -> VehicleClass | None:
        """Return a canonical class, or ``None`` when the source is excluded."""

        return self._mapping.get(source_class_name)


__all__ = ["VehicleClassMapper"]
