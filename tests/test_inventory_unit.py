"""Offline checks of the registry and of the inventory helpers."""

from __future__ import annotations

import pytest

from e2e import inventory as inv
from e2e.catalog import ALL_CASES

pytestmark = pytest.mark.unit


def _dev(name, dtype="server", model="Dell PowerEdge R640", dc="DC1", room="Hall A"):
    return {"name": name, "device_type": dtype, "model": model, "category": "it",
            "location": {"datacenter_code": dc, "room_name": room}}


def test_registry_has_no_duplicates():
    keys = [t.key for t in inv.INVENTORY]
    assert len(keys) == len(set(keys))
    assert len(inv.MODEL_IDS) == len(set(inv.MODEL_IDS))
    for t in inv.INVENTORY:
        assert t.models, f"{t.key} lists no model"


def test_every_fault_case_targets_a_registered_type():
    assert {c.device_type for c in ALL_CASES} <= inv.BY_KEY.keys()


def test_unregistered_types_and_models_are_named():
    devs = [_dev("a"), _dev("b", dtype="toaster"), _dev("c", model="Dell PowerEdge R9000")]
    assert inv.unregistered_types(devs) == ["toaster"]
    assert inv.unregistered_models(devs) == [("server", "Dell PowerEdge R9000")]
    assert inv.unregistered_models([_dev("a")]) == []


def test_duplicate_names_and_missing_location():
    devs = [_dev("a"), _dev("a"), _dev("b", dc=""), _dev("c", room=None)]
    assert inv.duplicate_names(devs) == ["a"]
    assert inv.without_location(devs) == ["b", "c"]


def test_devices_of_filters_by_type_and_model():
    devs = [_dev("a"), _dev("b", model="X"), _dev("c", dtype="switch")]
    assert [d["name"] for d in inv.devices_of(devs, "server")] == ["a", "b"]
    assert [d["name"] for d in inv.devices_of(devs, "server", "X")] == ["b"]
