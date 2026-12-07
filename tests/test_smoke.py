"""Read-only checks: the harness can reach and read everything. Never injects."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from e2e.catalog import ALL_CASES
from e2e.pages import HomePage
from e2e.waits import wait_until

pytestmark = pytest.mark.smoke


def test_simulator_lists_devices(sim):
    types = {c.device_type for c in ALL_CASES}
    devs = sim.devices(*types)
    have = {d["device_type"] for d in devs}
    assert types <= have, f"simulator has no {sorted(types - have)}"


def test_platform_knows_every_tested_type(dcim):
    missing = [t for t in sorted({c.device_type for c in ALL_CASES})
               if not dcim.devices(t, status=None, limit=1)]
    assert not missing, f"platform has no devices of type {missing}"


def test_monitoring_is_trusted(dcim):
    st = dcim.platform_state()
    assert str(st.get("state", "")).lower() != "blind", f"Monitoring blind: {st}"


def test_device_names_match_across_sides(sim, dcim):
    """The picker joins the two sides by name; a server sample must line up."""
    sample = [d["name"] for d in sim.devices("server")[:5]]
    assert sample and all(dcim.device_by_name(n) for n in sample), sample


def test_home_counter_matches_api(ui, dcim, settings):
    if ui is None:
        pytest.skip("--api-only")
    home = HomePage(ui, settings.dcim_url).goto()
    wait_until(lambda: home.counter_value("alarms") == dcim.sites_overview()["totals"]["rows_alarms"],
               settings.ui_timeout_s, interval_s=3, desc="Home Alarms counter equals API")


def test_alarm_panel_opens_and_lists(ui, settings):
    if ui is None:
        pytest.skip("--api-only")
    panel = HomePage(ui, settings.dcim_url).goto().open_alarms_panel()
    if panel.count() == 0:
        assert panel.empty_text(), "empty panel says why"
    else:
        expect(panel.rows().first).to_be_visible()
    panel.close()
