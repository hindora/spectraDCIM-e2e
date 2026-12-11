"""Inject one or more faults and check the Home counts, then clear and check again.

Per run: read the Home counts, inject, wait for the platform to raise alarms on
those devices, wait for the Home page to show exactly the expected change, hold
it for a settle period (a late duplicate would show up there), clear, and wait
for every count to return to the baseline. The undo record goes to the ledger
before each injection, as everywhere in this suite.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from playwright.sync_api import Page

from . import counts
from .clients import DcimClient, SimClient
from .config import Settings
from .count_cases import CountCase
from .ledger import Ledger
from .pages import HomePage
from .picker import Target, pick
from .waits import wait_until

SETTLE_S = 30


@dataclass
class Injected:
    case: CountCase
    target: Target
    ledger_key: str | None = None


@dataclass
class CountResult:
    cases: list[str]
    devices: list[str]
    alarms: list[str] = field(default_factory=list)       # "device: alarm_type (severity, class)"
    landed_on: dict[str, int] = field(default_factory=dict)  # icon -> change, as seen
    classes: dict[str, str] = field(default_factory=dict)   # device -> class(es) the platform gave
    outcome: str = "running"


class CountScenario:
    def __init__(self, cases: list[CountCase], s: Settings, sim: SimClient, dcim: DcimClient,
                 ledger: Ledger, page: Page | None):
        self.cases, self.s, self.sim, self.dcim, self.ledger, self.page = cases, s, sim, dcim, ledger, page
        self.inj: list[Injected] = []
        self.result = CountResult([c.id for c in cases], [])
        self._home: HomePage | None = None
        self._counted: list[tuple[str | None, str | None, str]] = []   # (icon, site, class) per fault

    # ------------------------------------------------------------ reading counts
    def _read(self) -> counts.HomeCounts:
        """The counts as the operator sees them (UI), or the API's with --api-only."""
        if self.page is None:
            ov = self.dcim.sites_overview()
            return counts.HomeCounts(counts.from_api(ov), {
                x["code"]: int(x["alarms"]["total"]) for x in ov["sites"]})
        if self._home is None:
            self._home = HomePage(self.page, self.s.dcim_url).goto()
        else:
            self._home.refresh_data()
        return counts.read_ui(self._home)

    def _api_tones(self) -> dict[str, int]:
        return counts.from_api(self.dcim.sites_overview())

    # ------------------------------------------------------------ run
    def run(self) -> CountResult:
        try:
            self._pick()
            base_ui = self._read()
            base_api = self._api_tones()
            if self.page is not None:
                assert base_ui.tones["alarms"] == base_api["alarms"], \
                    f"before injecting, Home shows {base_ui.tones['alarms']} alarms and the API {base_api['alarms']}"
            self._inject_all()
            self._wait_alarms()
            self._check_counts(base_ui, base_api)
            self._clear_all()
            self._wait_clear(base_ui)
            self.result.outcome = "passed"
        except BaseException:
            self.result.outcome = "failed"
            raise
        finally:
            self._teardown()
            self._report()
        return self.result

    def _pick(self) -> None:
        used: set[str] = set()
        for c in self.cases:
            # one device must not carry two faults in a run: every alarm must be traceable
            t = pick(c.as_fault_case(), self.s, self.sim, self.dcim, exclude=frozenset(used), model=c.model)
            used.add(t.name)
            self.inj.append(Injected(c, t))
        self.result.devices = [i.target.name for i in self.inj]

    def _inject_all(self) -> None:
        for i in self.inj:
            c, dev = i.case, i.target.sim["id"]
            if c.route == "fault":
                i.ledger_key = self.ledger.open({"op": "clear_fault", "device": dev, "fault": c.fault}, c.id)
                self.sim.start_fault(dev, c.fault)
            elif c.route == "plant":
                i.ledger_key = self.ledger.open({"op": "release_override", "device": dev, "point": c.fault}, c.id)
                self.sim.set_plant_override(dev, c.fault, c.value)
            else:                                   # sensor: the entry id is known only after the call
                i.ledger_key = self.ledger.open({"op": "noop", "note": f"creating sensor fault on {dev}"}, c.id)
                e = self.sim.start_sensor_fault(dev, c.fault, campaign="e2e", **c.params)
                self.ledger.update(i.ledger_key, {"op": "delete_entry", "id": e["id"]})
        for i in self.inj:
            c, dev = i.case, i.target.sim["id"]
            if c.route == "fault":
                wait_until(lambda dev=dev, c=c: c.fault in self.sim.faults(dev).get("active", []),
                           15, interval_s=1, desc=f"simulator lists {c.fault} active on {i.target.name}")
            elif c.route == "plant":
                wait_until(lambda dev=dev, c=c: c.fault in self.sim.plant_overrides(dev).get("overrides", {}),
                           15, interval_s=1, desc=f"simulator lists the override {c.fault} on {i.target.name}")
            else:
                wait_until(lambda i=i: any(e.get("device") in (i.target.sim["id"], i.target.sim["name"])
                                           for e in self.sim.active_entries()),
                           15, interval_s=1, desc=f"simulator lists the sensor fault on {i.target.name}")

    # ------------------------------------------------------------ platform
    def _own_open(self, i: Injected) -> list[dict]:
        """Open alarms on the device that are rows of their own (not folded symptoms)."""
        return [a for a in self.dcim.alarms(i.target.dcim["id"], include_symptoms=True)
                if not (a.get("is_symptom") or a.get("root_cause_alarm_id"))]

    def _wait_alarms(self) -> None:
        t0 = time.monotonic()
        for i in self.inj:
            left = max(self.s.scaled(i.case.within_s) - (time.monotonic() - t0), 5)
            wait_until(lambda i=i: self._own_open(i), left, interval_s=5,
                       desc=f"an alarm opens on {i.target.name} after {i.case.fault}")
            if i.case.alarm_type:
                wait_until(lambda i=i: i.case.alarm_type in {
                               a["alarm_type"] for a in self.dcim.alarms(i.target.dcim["id"], include_symptoms=True)},
                           60, interval_s=5, desc=f"{i.case.alarm_type} opens on {i.target.name}")

    def _describe(self) -> list[str]:
        out = []
        for i in self.inj:
            for a in self.dcim.alarms(i.target.dcim["id"], include_symptoms=True):
                fold = " (folded)" if a.get("is_symptom") or a.get("root_cause_alarm_id") else ""
                out.append(f"{i.target.name}: {a['alarm_type']} {a['severity']}/{a['response_class']}{fold}")
        return out

    # ------------------------------------------------------------ the counts
    def _expected_faults(self) -> list[tuple[str | None, str | None, str]]:
        """What each fault must do to the counts, by the class the platform gave it.

        An alarm-class fault moves the Alarms icon, its category icon and its DC card; an
        alert-class fault only its category icon. One fault must raise one row of its class
        (no double counting at the source).
        """
        out: list[tuple[str | None, str | None, str]] = []
        for i in self.inj:
            rows = self._own_open(i)
            self.result.classes[i.target.name] = ",".join(
                sorted({f"{a['alarm_type']}:{a['response_class']}" for a in rows}))
            alarms = [a for a in rows if counts.counts_in_total(a["response_class"])]
            alerts = [a for a in rows if a["response_class"] == "alert"]
            for kind, found in (("alarm", alarms), ("alert", alerts)):
                assert len(found) <= 1, (
                    f"{i.case.fault} on {i.target.name} raised {len(found)} {kind} rows, expected 1: "
                    f"{[(a['alarm_type'], a['severity']) for a in found]}")
            if alarms:
                out.append((i.case.tone, i.target.site, "alarm"))
            elif alerts:
                out.append((i.case.tone, i.target.site, "alert"))
        return out

    def _problems(self, base_ui: counts.HomeCounts) -> list[str]:
        d = self._read().minus(base_ui)
        return counts.check_delta(d, self._counted)

    def _check_counts(self, base_ui: counts.HomeCounts, base_api: dict[str, int]) -> None:
        ui_s = self.s.ui_timeout_s
        last: list[str] = []
        self._counted = self._expected_faults()

        def right() -> bool:
            nonlocal last
            last = self._problems(base_ui)
            return not last

        try:
            wait_until(right, ui_s + 60, interval_s=4, desc="Home counts show exactly the injected faults")
        except AssertionError as exc:
            self.result.alarms = self._describe()
            raise AssertionError(f"{exc}\nproblems: {last}\nalarms: {self.result.alarms}") from None
        self.result.alarms = self._describe()
        # A duplicate or a late folding would move the numbers after the first match.
        time.sleep(SETTLE_S)
        assert self._expected_faults() == self._counted, (
            f"the alarm rows changed while settling: {self._describe()}")
        late = self._problems(base_ui)
        assert not late, f"counts changed after settling {SETTLE_S} s: {late}\nalarms: {self._describe()}"
        # The API the page is built from must agree with what the page shows.
        api = self._api_tones()
        delta_api = {k: api[k] - base_api[k] for k in api}
        n_alarm = sum(1 for _, _, c in self._counted if c == "alarm")
        assert delta_api["alarms"] == n_alarm, f"API total changed by {delta_api['alarms']:+d}, expected {n_alarm:+d}"
        # rows_alarms_by_group holds alarms only; an alert's category count is not in it.
        for tone in {tn for tn, _, c in self._counted if tn and c == "alarm"}:
            assert delta_api[tone] >= 1, f"API shows no change under {tone}: {delta_api}"
        self.result.landed_on = {k: v for k, v in delta_api.items() if v and k != "alarms"}

    # ------------------------------------------------------------ clear
    def _clear_all(self) -> None:
        for i in self.inj:
            self._undo(i)

    def _wait_clear(self, base_ui: counts.HomeCounts) -> None:
        limit = max(self.s.scaled(c.clear_s) for c in self.cases)
        wait_until(lambda: not any(self._own_open(i) for i in self.inj), limit, interval_s=10,
                   desc="every alarm of the injected faults clears on the platform")
        left: list[str] = []

        def flat() -> bool:
            nonlocal left
            left = counts.is_flat(self._read().minus(base_ui))
            return not left

        try:
            wait_until(flat, self.s.ui_timeout_s + 60, interval_s=4,
                       desc="Home counts return to the baseline")
        except AssertionError as exc:
            raise AssertionError(f"{exc}\nstill different from before: {left}") from None

    # ------------------------------------------------------------ teardown
    def _undo(self, i: Injected) -> None:
        if i.ledger_key is None:
            return
        undo = self.ledger.pending().get(i.ledger_key, {}).get("undo")
        if undo:
            self.sim.apply_undo(undo)
        self.ledger.close(i.ledger_key)
        i.ledger_key = None

    def _teardown(self) -> None:
        errors = []
        for i in self.inj:
            try:
                self._undo(i)
            except Exception as exc:        # noqa: BLE001 - stays in the ledger for cleanup
                errors.append(f"undo of {i.case.fault} on {i.target.name} failed "
                              f"(left in ledger, run tools/cleanup.py): {exc}")
        if errors and self.result.outcome == "passed":
            raise AssertionError("; ".join(errors))

    def _report(self) -> None:
        self.s.report_dir.mkdir(exist_ok=True)
        with (self.s.report_dir / "counts.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "target": self.s.target,
                                **self.result.__dict__}) + "\n")
