"""Fixtures and safety gates for the alarm end-to-end suite."""

from __future__ import annotations

import json
import os

import pytest

from e2e.catalog import FaultCase
from e2e.clients import DcimClient, SimClient
from e2e.config import Settings, load
from e2e.count_scenario import CountScenario
from e2e.ledger import Ledger
from e2e.picker import NoCandidate
from e2e.scenario import Scenario


def pytest_addoption(parser: pytest.Parser) -> None:
    g = parser.getgroup("spectraDCIM e2e")
    g.addoption("--target", default=os.environ.get("E2E_TARGET", "faber"),
                help="environment: reads .env.<target> (faber, demo, ...)")
    g.addoption("--allow-inject", action="store_true",
                help="permit tests that inject faults into the live simulator")
    g.addoption("--api-only", action="store_true",
                help="check simulator and platform API only; skip the browser checks")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    allow = config.getoption("--allow-inject")
    target = config.getoption("--target")
    demo_ok = os.environ.get("E2E_ALLOW_DEMO") == "1"
    plant_ok = os.environ.get("E2E_ALLOW_PLANT") == "1"
    for item in items:
        if "plant" in item.keywords and not plant_ok:
            item.add_marker(pytest.mark.skip(
                reason="can cascade to devices behind it or is a life-safety event: set E2E_ALLOW_PLANT=1"))
        if "inject" not in item.keywords:
            continue
        if not allow:
            item.add_marker(pytest.mark.skip(reason="injects a live fault: pass --allow-inject"))
        elif target != "faber" and not demo_ok:
            item.add_marker(pytest.mark.skip(
                reason=f"target {target!r}: injection outside Faber needs E2E_ALLOW_DEMO=1"))


# ------------------------------------------------------------------ session

@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    return load(pytestconfig.getoption("--target"))


@pytest.fixture(scope="session")
def sim(settings: Settings):
    c = SimClient(settings.sim_url, settings.sim_user, settings.sim_password,
                  verify=settings.verify_tls)
    yield c
    c.close()


@pytest.fixture(scope="session")
def dcim(settings: Settings):
    c = DcimClient(settings.dcim_api_url, settings.dcim_user, settings.dcim_password,
                   verify=settings.verify_tls)
    yield c
    c.close()


@pytest.fixture(scope="session")
def estate(dcim: DcimClient) -> list[dict]:
    """Every device on the platform, read once per run."""
    return dcim.all_devices()


@pytest.fixture(scope="session")
def ledger(settings: Settings) -> Ledger:
    led = Ledger(settings.ledger_path)
    left = led.pending()
    if left:
        pytest.exit(f"{len(left)} injection(s) from an earlier run were never undone "
                    f"({settings.ledger_path.name}). Run: python tools/cleanup.py "
                    f"--target {settings.target}", returncode=3)
    return led


@pytest.fixture(scope="session")
def monitoring_trusted(dcim: DcimClient) -> None:
    """Fault tests are meaningless while the platform says it cannot see."""
    st = dcim.platform_state()
    if str(st.get("state", "")).lower() == "blind":
        pytest.skip("platform reports 'Monitoring blind' (telemetry stale or a critical "
                    f"platform condition): {json.dumps(st)[:300]}")


# ------------------------------------------------------------------ browser

@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict, settings: Settings) -> dict:
    return {**browser_context_args, "ignore_https_errors": not settings.verify_tls,
            "viewport": {"width": 1680, "height": 1050}}


@pytest.fixture
def ui(request: pytest.FixtureRequest, dcim: DcimClient):
    """A logged-in page, or None with --api-only.

    The app mounts its shell when localStorage['dcim.token'] is set before load,
    so the token is planted by an init script instead of typing the form.
    """
    if request.config.getoption("--api-only"):
        return None
    page = request.getfixturevalue("page")
    token = dcim.fresh_token()
    page.context.add_init_script(f"window.localStorage.setItem('dcim.token', {json.dumps(token)});")
    return page


# ------------------------------------------------------------------ cases

@pytest.fixture
def run_counts(settings: Settings, sim: SimClient, dcim: DcimClient, ledger: Ledger,
               monitoring_trusted: None, ui):
    def _run(cases):
        try:
            return CountScenario(cases, settings, sim, dcim, ledger, ui).run()
        except NoCandidate as exc:
            pytest.skip(str(exc))
    return _run


@pytest.fixture
def run_case(settings: Settings, sim: SimClient, dcim: DcimClient, ledger: Ledger,
             monitoring_trusted: None, ui):
    def _run(case: FaultCase):
        try:
            return Scenario(case, settings, sim, dcim, ledger, ui).run()
        except NoCandidate as exc:
            pytest.skip(str(exc))
    return _run
