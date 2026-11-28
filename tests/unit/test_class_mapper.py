"""Unit tests for configured canonical class mapping."""

import pytest

from traffic_junction.detection.class_mapper import VehicleClassMapper
from traffic_junction.domain.enums import VehicleClass
from traffic_junction.domain.exceptions import ConfigurationError


def test_maps_configured_vehicle_class() -> None:
    mapper = VehicleClassMapper({"car": "car", "truck": "truck"})

    assert mapper.map("car") is VehicleClass.CAR
    assert mapper.map("truck") is VehicleClass.TRUCK


def test_excludes_unmapped_source_class() -> None:
    mapper = VehicleClassMapper({"car": "car"})

    assert mapper.map("person") is None
    assert mapper.map("traffic light") is None


def test_supports_explicit_other_vehicle_mapping() -> None:
    mapper = VehicleClassMapper({"bicycle": "other_vehicle"})

    assert mapper.map("bicycle") is VehicleClass.OTHER_VEHICLE


def test_rejects_invalid_canonical_vehicle_class() -> None:
    with pytest.raises(ConfigurationError, match="Invalid canonical vehicle class"):
        VehicleClassMapper({"car": "passenger_car"})
