"""Offline checks of the harness itself. No simulator, no platform, no browser."""

from __future__ import annotations

import pytest

from e2e.catalog import ALL_CASES, _inlet_bias_expect, _thermal_paste_expect
from e2e.humanise import humanise
from e2e.ledger import Ledger
from e2e.picker import _peer

pytestmark = pytest.mark.unit

SEVERITIES = ("CRITICAL", "MAJOR", "MINOR", "WARNING", "INFO")


def _all_expects():
    for c in ALL_CASES:
        yield from ((c, e) for e in c.expects)
    for fn, dev in ((_thermal_paste_expect, {"cpu_temp": 70}), (_inlet_bias_expect, {"inlet_temp": 22})):
        yield from ((None, e) for e in fn(dev))


@pytest.mark.parametrize("case,exp", list(_all_expects()),
                         ids=lambda v: getattr(v, "id", None) or getattr(v, "alarm_type", ""))
def test_expectation_obeys_class_cap(case, exp):
    """Platform rule (alert_taxonomy.py:435-451): an alert is at most MINOR, an alarm at least MAJOR."""
    assert exp.severity in SEVERITIES
    if exp.response_class == "alert":
        assert exp.severity in ("MINOR", "WARNING", "INFO"), exp
    else:
        assert exp.severity in ("CRITICAL", "MAJOR"), exp


def test_every_case_is_actionable():
    for c in ALL_CASES:
        assert c.expects or c.expects_for or c.observe_s, f"{c.id}: no expectation and no watch"
        if c.clear.kind == "trap":
            assert c.clear.trap, c.id
        if c.inject.kind == "link":
            assert c.inject.peer_type, c.id


@pytest.mark.parametrize("key,text", [
    ("cpu_temp_critical", "CPU temp critical"),
    ("psu_failure", "PSU failure"),
    ("bgp_session_down", "BGP session down"),
    ("device_restarted", "Device restarted"),
    ("memory_high", "Memory high"),
])
def test_humanise_matches_ui(key, text):
    assert humanise(key) == text


def test_thermal_paste_expectation_follows_baseline():
    assert _thermal_paste_expect({"cpu_temp": 70})[0].alarm_type == "cpu_temp_critical"
    assert _thermal_paste_expect({"cpu_temp": 64})[0].alarm_type == "cpu_temp_high"
    assert _thermal_paste_expect({"cpu_temp": 50}) == ()
    assert _thermal_paste_expect({}) == ()


def test_ledger_round_trip(tmp_path):
    led = Ledger(tmp_path / "l.json")
    k = led.open({"op": "noop"}, "X-1")
    led.update(k, {"op": "clear_fault", "device": "d", "fault": "cpu_high"})
    assert led.pending()[k]["undo"]["fault"] == "cpu_high"
    led.close(k)
    assert led.pending() == {}


def test_peer_skips_broken_and_wrong_type():
    devs = {"s1": {"device_type": "server"}, "sw1": {"device_type": "switch", "name": "SW1"},
            "sw2": {"device_type": "switch", "name": "SW2"}, "r1": {"device_type": "router"}}
    links = [{"src_id": "sw1", "dst_id": "s1", "broken": True},
             {"src_id": "r1", "dst_id": "s1"},
             {"src_id": "s1", "dst_id": "sw2"}]
    assert _peer("s1", "switch", links, devs)["name"] == "SW2"
    assert _peer("s1", "firewall", links, devs) is None
