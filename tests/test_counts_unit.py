"""Offline checks of the count rules and of the fault catalog."""

from __future__ import annotations

import pytest

from e2e import inventory as inv
from e2e.count_cases import BY_ID, CASES, MULTI
from e2e.counts import TONES, TYPE_TONE, HomeCounts, check_delta, from_api, is_flat

pytestmark = pytest.mark.unit



def _delta(tones: dict[str, int], sites: dict[str, int]) -> HomeCounts:
    return HomeCounts({**dict.fromkeys(TONES, 0), **tones}, sites)


def test_one_power_fault_counted_once_passes():
    assert check_delta(_delta({"alarms": 1, "pwr": 1}, {"DC1": 1, "DC2": 0}), [("pwr", "DC1")]) == []


def test_double_counting_is_caught():
    p = check_delta(_delta({"alarms": 2, "pwr": 2}, {"DC1": 2}), [("pwr", "DC1")])
    assert any("Alarms icon changed by +2" in x for x in p)
    assert any("pwr icon changed by +2" in x for x in p)
    assert any("DC card DC1 changed by +2" in x for x in p)


def test_wrong_icon_is_caught():
    p = check_delta(_delta({"alarms": 1, "cool": 1}, {"DC1": 1}), [("pwr", "DC1")])
    assert any("pwr icon changed by +0, expected +1" in x for x in p)
    assert any("cool icon changed by +1, expected +0" in x for x in p)


def test_wrong_dc_card_is_caught():
    p = check_delta(_delta({"alarms": 1, "pwr": 1}, {"DC1": 0, "DC2": 1}), [("pwr", "DC1")])
    assert any("DC card DC1" in x for x in p) and any("DC card DC2" in x for x in p)


def test_two_icons_for_one_alarm_is_caught():
    p = check_delta(_delta({"alarms": 1, "pwr": 1, "vis": 1}, {"DC1": 1}), [("pwr", "DC1")])
    assert any("vis icon changed by +1" in x for x in p)


def test_several_faults():
    faults = [("pwr", "DC1"), ("pwr", "DC2"), ("it", "DC1")]
    ok = _delta({"alarms": 3, "pwr": 2, "it": 1}, {"DC1": 2, "DC2": 1})
    assert check_delta(ok, faults) == []
    bad = _delta({"alarms": 3, "pwr": 3, "it": 0}, {"DC1": 2, "DC2": 1})
    assert check_delta(bad, faults)


def test_undecided_category_must_land_on_exactly_one_icon():
    assert check_delta(_delta({"alarms": 1, "fire": 1}, {"DC1": 1}), [(None, "DC1")]) == []
    assert check_delta(_delta({"alarms": 1}, {"DC1": 1}), [(None, "DC1")])
    assert check_delta(_delta({"alarms": 1, "fire": 1, "vis": 1}, {"DC1": 1}), [(None, "DC1")])


def test_flat_after_clear():
    assert is_flat(_delta({}, {"DC1": 0})) == []
    assert is_flat(_delta({"alarms": 1, "pwr": 1}, {"DC1": 1}))


def test_from_api_maps_groups_to_icons():
    ov = {"totals": {"rows_alarms": 3, "rows_alarms_by_group": {
        "power": 2, "cooling_env": 1, "it_network": 0, "visibility": 0, "capacity": 0,
        "security": 0, "fire": 0}}}
    got = from_api(ov)
    assert (got["alarms"], got["pwr"], got["cool"], got["it"]) == (3, 2, 1, 0)


def test_catalog_is_consistent():
    assert len(BY_ID) == len(CASES)
    for c in CASES:
        assert c.device_type in inv.BY_KEY, c
        assert c.device_type in TYPE_TONE, f"no icon rule for {c.device_type}"
    assert set(MULTI) <= BY_ID.keys()
    tones = {BY_ID[i].tone for i in MULTI}
    assert tones == {"pwr", "it"}


def test_power_types_map_to_power_and_cooling_to_cooling():
    assert {TYPE_TONE[t] for t in ("ats", "ups", "pdu", "generator")} == {"pwr"}
    assert {TYPE_TONE[t] for t in ("chiller", "crah", "pump")} == {"cool"}


def test_plant_cases_are_flagged():
    flagged = {c.fault for c in CASES if c.plant}
    for f in ("mcc_breaker_trip", "utility_loss", "swgr_bus_fault", "pdu_breaker_trip", "smoke_fire2"):
        assert f in flagged
    assert not any(c.plant for c in CASES if c.device_type == "ats")


def test_every_device_type_has_a_case_or_a_stated_reason():
    from e2e.count_cases import NOT_FAULTABLE
    with_case = {c.device_type for c in CASES}
    for t in inv.INVENTORY:
        assert t.key in with_case or t.key in NOT_FAULTABLE, f"{t.key}: no count case and no reason"
    assert not (with_case & NOT_FAULTABLE.keys())
    assert with_case | NOT_FAULTABLE.keys() == inv.BY_KEY.keys()


def test_routes_carry_what_they_need():
    for c in CASES:
        assert c.route in ("fault", "plant", "sensor"), c
        if c.route == "sensor":
            assert c.params, f"{c.id}: a sensor fault needs params"
        if c.route == "plant":
            assert c.fault[0].isupper(), f"{c.id}: plant points are BACnet names, e.g. Alarm_FlowLoss"
        if c.route == "fault":
            assert c.fault.islower(), c


def test_cooling_multi_case_is_all_cooling_and_not_plant():
    from e2e.count_cases import MULTI_COOLING
    assert {BY_ID[i].tone for i in MULTI_COOLING} == {"cool"}
    assert not any(BY_ID[i].plant for i in MULTI_COOLING)
    assert len({BY_ID[i].device_type for i in MULTI_COOLING}) == 1


def test_as_fault_case_uses_the_menu_only_for_the_menu_route():
    assert BY_ID["CNT-ATS-01"].as_fault_case().inject.kind == "fault"
    assert BY_ID["CNT-CRAH-01"].as_fault_case().inject.kind == "sensor"   # not on the device menu
    assert BY_ID["CNT-TX-01"].as_fault_case().inject.kind == "sensor"


def test_plant_override_undo_releases_only_a_held_point():
    from e2e.clients import SimClient
    calls = []
    sim = object.__new__(SimClient)
    sim.plant_overrides = lambda dev: {"overrides": {"Alarm_FlowLoss": 1}}
    sim.set_plant_override = lambda dev, point, value: calls.append((dev, point, value))
    sim.apply_undo({"op": "release_override", "device": "d1", "point": "Alarm_FlowLoss"})
    sim.apply_undo({"op": "release_override", "device": "d1", "point": "Alarm_Other"})   # not held: no call
    assert calls == [("d1", "Alarm_FlowLoss", None)]


def test_sweep_covers_every_model_of_every_faultable_type_without_plant_cases():
    from e2e.count_cases import SWEEP
    swept = {(c.device_type, c.model) for c in SWEEP}
    expected = {(t.key, m.name) for t in inv.INVENTORY for m in t.models
                if any(c.device_type == t.key and not c.plant for c in CASES)}
    assert swept == expected
    assert not any(c.plant for c in SWEEP)
    assert len({c.id for c in SWEEP}) == len(SWEEP)


def test_alert_moves_only_its_category_icon():
    from e2e import counts
    assert counts.counts_in_total("alarm") and not counts.counts_in_total("alert")
    ok = _delta({"cool": 1}, {"DC1": 0})                      # Alarms +0, Cooling +1, DC card +0
    assert check_delta(ok, [("cool", "DC1", "alert")]) == []
    # the Alarms icon or the DC card counting an alert is wrong
    assert any("Alarms icon" in x for x in check_delta(_delta({"alarms": 1, "cool": 1}, {"DC1": 0}), [("cool", "DC1", "alert")]))
    assert any("DC card DC1" in x for x in check_delta(_delta({"cool": 1}, {"DC1": 1}), [("cool", "DC1", "alert")]))
    # an alert that moves no category icon is wrong
    assert any("cool icon" in x for x in check_delta(_delta({}, {"DC1": 0}), [("cool", "DC1", "alert")]))


def test_alarm_and_alert_together():
    faults = [("pwr", "DC1", "alarm"), ("it", "DC1", "alert")]
    assert check_delta(_delta({"alarms": 1, "pwr": 1, "it": 1}, {"DC1": 1}), faults) == []
    assert check_delta(_delta({"alarms": 2, "pwr": 1, "it": 1}, {"DC1": 2}), faults)
