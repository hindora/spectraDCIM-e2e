"""One case, end to end: inject, verify the simulator, verify the platform,
verify the UI, clear, verify the clear. Every step is in the test plan (§3).
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from playwright.sync_api import Page, expect

from .catalog import Expect, FaultCase
from .clients import DcimClient, SimClient
from .config import Settings
from .humanise import humanise
from .ledger import Ledger
from .pages import AlarmPanel, HomePage
from .picker import Target, pick
from .waits import hold_true, wait_until

CAMPAIGN = "e2e"


def row_label(alarm_type: str) -> str:
    """What the panel prints after '<device>: ' (a link row has its own form)."""
    return "Link down" if alarm_type == "link_down" else humanise(alarm_type)


@dataclass
class Result:
    case: str
    device: str = ""
    peer: str | None = None
    raised_s: dict[str, float] = field(default_factory=dict)
    cleared_s: float | None = None
    outcome: str = "running"


class Scenario:
    def __init__(self, case: FaultCase, s: Settings, sim: SimClient, dcim: DcimClient,
                 ledger: Ledger, page: Page | None):
        self.case, self.s, self.sim, self.dcim = case, s, sim, dcim
        self.ledger, self.page = ledger, page
        self.result = Result(case=case.id)
        self.target: Target | None = None
        self._ledger_key: str | None = None
        self._raised: dict[str, dict] = {}

    # ================================================================ run
    def run(self) -> Result:
        c = self.case
        self.target = t = pick(c, self.s, self.sim, self.dcim)
        self.result.device, self.result.peer = t.name, (t.peer_dcim or {}).get("name")
        expects = c.expects_for(t.sim) if c.expects_for else c.expects
        baseline = self._open_alarm_ids()

        t0 = time.monotonic()
        try:
            self._inject()
            self._verify_injected()
            if expects:
                self._wait_raised(expects, baseline, t0)
                self._assert_nothing_unexpected(expects, baseline)
                if self.page is not None:
                    self._check_ui_raised(expects)
                    if c.ack:
                        self._ack_in_ui(expects)
            else:
                self._assert_quiet(baseline)
            t1 = time.monotonic()
            self._clear()
            if expects:
                self._wait_cleared(t1)
                if self.page is not None:
                    self._check_ui_cleared(expects)
            self.result.outcome = "passed"
        except BaseException:
            self.result.outcome = "failed"
            raise
        finally:
            self._teardown(baseline)
            self._report()
        return self.result

    # ================================================================ inject
    def _inject(self) -> None:
        c, t = self.case, self.target
        assert t is not None
        dev = t.sim["id"]
        inj = c.inject
        if inj.kind == "fault":
            self._ledger_key = self.ledger.open(
                {"op": "clear_fault", "device": dev, "fault": inj.name}, c.id)
            self.sim.start_fault(dev, inj.name)
        elif inj.kind in ("degradation", "sensor"):
            # id unknown until created; the campaign tag lets cleanup find it anyway
            self._ledger_key = self.ledger.open(
                {"op": "noop", "note": f"creating {inj.kind} {inj.name} on {dev} (campaign {CAMPAIGN})"}, c.id)
            if inj.kind == "degradation":
                e = self.sim.start_degradation(dev, inj.name, inj.params["rate_per_h"],
                                               inj.params["target"], campaign=CAMPAIGN)
                undo = {"op": "delete_entry", "id": e["id"], "restore": True}
            else:
                e = self.sim.start_sensor_fault(dev, inj.name, campaign=CAMPAIGN, **inj.params)
                undo = {"op": "delete_entry", "id": e["id"]}
            self.ledger.update(self._ledger_key, undo)
        elif inj.kind == "link":
            assert t.peer_sim is not None
            undo = {"op": "restore_link", "src": dev, "dst": t.peer_sim["id"]}
            self._ledger_key = self.ledger.open(undo, c.id)
            self.sim.break_link(dev, t.peer_sim["id"], inj.name)
        elif inj.kind == "trap":
            undo = ({"op": "trap", "device": dev, "trap_type": c.clear.trap}
                    if c.clear.kind == "trap" else {"op": "noop"})
            self._ledger_key = self.ledger.open(undo, c.id)
            self.sim.send_trap(dev, inj.name, **inj.params)

    def _verify_injected(self) -> None:
        """Oracle 1: the simulator says the fault is on."""
        c, t = self.case, self.target
        assert t is not None
        dev = t.sim["id"]
        k = c.inject.kind
        if k == "fault":
            wait_until(lambda: c.inject.name in self.sim.faults(dev).get("active", []), 15,
                       interval_s=1, desc=f"simulator lists {c.inject.name} active on {t.name}")
        elif k in ("degradation", "sensor"):
            # entries name the device by its NAME, not its id
            wait_until(lambda: any(e.get("device") in (dev, t.sim["name"]) for e in self.sim.active_entries()), 15,
                       interval_s=1, desc=f"simulator lists the {k} on {t.name}")
        elif k == "link":
            assert t.peer_sim is not None
            wait_until(lambda: self.sim.link_broken(dev, t.peer_sim["id"]) is True, 15,
                       interval_s=1, desc=f"simulator shows {t.name} <-> {t.peer_sim['name']} broken")
        elif k == "trap":
            wait_until(lambda: any(x.get("device_id") == dev and
                                   x.get("trap_type", "").upper().endswith(c.inject.name)
                                   for x in self.sim.recent_traps(50)), 15, interval_s=1,
                       desc=f"simulator trap log shows {c.inject.name} from {t.name}")

    # ================================================================ platform
    def _open_alarm_ids(self) -> set[str]:
        assert self.target is not None
        return {a["id"] for d in self.target.dcim_ids for a in self.dcim.alarms(d)}

    def _new_open(self, baseline: set[str]) -> list[dict]:
        assert self.target is not None
        return [a for d in self.target.dcim_ids for a in self.dcim.alarms(d) if a["id"] not in baseline]

    def _wait_raised(self, expects: tuple[Expect, ...], baseline: set[str], t0: float) -> None:
        """Oracle 2: each expected alarm opens in time, with the right attributes."""
        for e in sorted(expects, key=lambda e: e.within_s):
            deadline = self.s.scaled(e.within_s) - (time.monotonic() - t0)

            def found(e: Expect = e) -> dict | None:
                return next((a for a in self._new_open(baseline) if a["alarm_type"] == e.alarm_type), None)

            a = wait_until(found, max(deadline, 5), interval_s=5,
                           desc=f"{e.alarm_type} opens on {self.target.name}")   # type: ignore[union-attr]
            self.result.raised_s[e.alarm_type] = round(time.monotonic() - t0, 1)
            self._raised[e.alarm_type] = a
            assert a["severity"] == e.severity, \
                f"{e.alarm_type}: severity {a['severity']}, expected {e.severity}"
            assert a["response_class"] == e.response_class, \
                f"{e.alarm_type}: class {a['response_class']}, expected {e.response_class}"
            assert a["state"] == "ACTIVE", f"{e.alarm_type}: state {a['state']}, expected ACTIVE"

        # Folding is judged only once every expected alarm is open: the parent
        # (e.g. cpu_saturated, 300 s later) may arrive long after the symptom.
        # The correlator runs on its own sweep, so give it a minute.
        for e in expects:
            if e.own_row:
                continue
            alarm_id = self._raised[e.alarm_type]["id"]
            wait_until(lambda alarm_id=alarm_id: (lambda a: a.get("is_symptom") or a.get("root_cause_alarm_id"))(
                           self.dcim.alarm(alarm_id)),
                       self.s.scaled(90), interval_s=5,
                       desc=f"{e.alarm_type} is folded under another alarm")

    def _assert_nothing_unexpected(self, expects: tuple[Expect, ...], baseline: set[str]) -> None:
        ok = {e.alarm_type for e in expects} | set(self.case.allowed)
        extra = sorted({a["alarm_type"] for a in self._new_open(baseline)} - ok)
        assert not extra, f"unexpected alarms opened on {self.target.names}: {extra}"  # type: ignore[union-attr]

    def _assert_quiet(self, baseline: set[str]) -> None:
        ok = set(self.case.allowed)
        hold_true(lambda: not ({a["alarm_type"] for a in self._new_open(baseline)} - ok),
                  self.s.scaled(self.case.observe_s),
                  desc=f"no alarm on {self.target.name} for {self.case.observe_s} s")  # type: ignore[union-attr]

    def _clear(self) -> None:
        c = self.case
        if c.clear.kind == "undo":
            self._undo()
        elif c.clear.kind == "trap":
            self._undo()                          # the ledger holds the clearing trap
        elif c.clear.kind == "hand":
            for a in self._raised.values():
                if self.dcim.alarm(a["id"])["state"] != "CLEARED":
                    self.dcim.clear(a["id"])
            self._undo()
        elif c.clear.kind == "age":
            self._undo()                          # nothing to send; it must age out

    def _wait_cleared(self, t1: float) -> None:
        limit = self.s.scaled(self.case.clear.within_s)
        for t, a in self._raised.items():
            wait_until(lambda a=a: self.dcim.alarm(a["id"])["state"] == "CLEARED",
                       max(limit - (time.monotonic() - t1), 5), interval_s=10,
                       desc=f"{t} on {self.target.name} clears")   # type: ignore[union-attr]
        self.result.cleared_s = round(time.monotonic() - t1, 1)

    # ================================================================ UI
    def _panel(self) -> AlarmPanel:
        t = self.target
        assert t is not None and self.page is not None
        if t.room_id:
            panel = AlarmPanel.open_for_room(self.page, self.s.dcim_url, t.room_id)
        else:
            panel = HomePage(self.page, self.s.dcim_url).goto().open_alarms_panel()
        panel.search(t.name)
        return panel

    def _check_ui_raised(self, expects: tuple[Expect, ...]) -> None:
        """Oracle 3: panel row, detail modal and Home counters agree with the API."""
        t = self.target
        assert t is not None and self.page is not None
        ui_ms = self.s.ui_timeout_s * 1000
        panel = self._panel()
        for e in expects:
            rows = panel.find_rows(devices=t.names, label=row_label(e.alarm_type))
            if not e.own_row:
                expect(rows, f"{e.alarm_type} is folded: no row of its own").to_have_count(0, timeout=ui_ms)
                continue
            expect(rows, f"one panel row for {e.alarm_type}").to_have_count(1, timeout=ui_ms)
            row = panel.read_row(rows.first)
            assert row.severity == e.severity.replace("_", " "), f"row severity {row.severity}"
            if row.cls is not None:
                assert row.cls == e.response_class.upper(), f"row class {row.cls}"
            if e.alarm_type != "link_down":
                assert row.name.startswith(f"{t.name}: {row_label(e.alarm_type)}"), f"row text {row.name!r}"
            detail = panel.open_detail(rows.first)
            if e.alarm_type != "link_down":
                assert detail.label == f"{humanise(e.alarm_type)} on {t.name}", detail.label
            assert detail.severity == e.severity.replace("_", " ")
            assert detail.cls == e.response_class.upper()
            assert detail.states and detail.states[0] == "Unacknowledged", detail.states
            detail.close()
        panel.close()
        self._check_home(expects)

    def _check_home(self, expects: tuple[Expect, ...]) -> None:
        """The Alarms counter equals the API's figure, and the site lights up."""
        t = self.target
        assert t is not None and self.page is not None
        home = HomePage(self.page, self.s.dcim_url).goto()

        def agree() -> bool:
            api = self.dcim.sites_overview()["totals"]["rows_alarms"]
            return home.counter_value("alarms") == api

        wait_until(agree, self.s.ui_timeout_s, interval_s=3,
                   desc="Home Alarms counter equals /sites/overview rows_alarms")
        if any(e.response_class == "alarm" and e.own_row for e in expects) and t.site:
            expect(home.site_alm_tile(t.site)).to_have_class(
                re.compile(r"\bon\b"), timeout=self.s.ui_timeout_s * 1000)

    def _ack_in_ui(self, expects: tuple[Expect, ...]) -> None:
        t = self.target
        assert t is not None
        e = next(e for e in expects if e.own_row)
        panel = self._panel()
        rows = panel.find_rows(devices=t.names, label=row_label(e.alarm_type))
        detail = panel.open_detail(rows.first)
        detail.acknowledge(f"e2e {self.case.id}")
        detail.close()
        panel.close()
        alarm_id = self._raised[e.alarm_type]["id"]
        wait_until(lambda: self.dcim.alarm(alarm_id)["state"] == "ACKNOWLEDGED", 30,
                   interval_s=2, desc="API shows the alarm ACKNOWLEDGED")
        # Reopened, the modal must say so.
        panel = self._panel()
        rows = panel.find_rows(devices=t.names, label=row_label(e.alarm_type))
        detail = panel.open_detail(rows.first)
        assert detail.states and detail.states[0] == "Acknowledged", \
            f"reopened modal reads {detail.states}, expected Acknowledged"
        detail.close()
        panel.close()

    def _check_ui_cleared(self, expects: tuple[Expect, ...]) -> None:
        """Oracle 4: gone from Live, present in History as Cleared."""
        t = self.target
        assert t is not None
        ui_ms = self.s.ui_timeout_s * 1000
        panel = self._panel()
        for e in expects:
            if not e.own_row:
                continue
            rows = panel.find_rows(devices=t.names, label=row_label(e.alarm_type))
            expect(rows, f"{e.alarm_type} left the Live tab").to_have_count(0, timeout=ui_ms)
        panel.tab("History")
        for e in expects:
            if not e.own_row:
                continue
            rows = panel.find_rows(devices=t.names, label=row_label(e.alarm_type))
            expect(rows.first, f"{e.alarm_type} is in History").to_be_visible(timeout=ui_ms)
            status = panel.read_row(rows.first).status or ""
            assert "Cleared" in status, f"History status {status!r}, expected Cleared"
        panel.close()

    # ================================================================ teardown
    def _undo(self) -> None:
        if self._ledger_key is None:
            return
        undo = self.ledger.pending().get(self._ledger_key, {}).get("undo")
        if undo:
            self.sim.apply_undo(undo)
        self.ledger.close(self._ledger_key)
        self._ledger_key = None

    def _teardown(self, baseline: set[str]) -> None:
        """Whatever happened, take the fault off and leave no alarm of ours open."""
        errors: list[str] = []
        try:
            self._undo()
        except Exception as exc:        # noqa: BLE001 - kept in the ledger for cleanup
            errors.append(f"undo failed (left in ledger, run tools/cleanup.py): {exc}")
        if self.case.inject.kind == "trap" and self.case.clear.kind != "age" and self.target:
            # one-off traps have no clearing event: an operator clears them
            try:
                for a in self._new_open(baseline):
                    if a["alarm_type"] in {e.alarm_type for e in self.case.expects}:
                        self.dcim.clear(a["id"])
            except Exception as exc:    # noqa: BLE001
                errors.append(f"hand clear failed: {exc}")
        if errors and self.result.outcome == "passed":
            raise AssertionError("; ".join(errors))

    def _report(self) -> None:
        self.s.report_dir.mkdir(exist_ok=True)
        with (self.s.report_dir / "timings.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "target": self.s.target,
                                **self.result.__dict__}) + "\n")
