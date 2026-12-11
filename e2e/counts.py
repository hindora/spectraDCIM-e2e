"""Alarm counts as the Home page shows them, and the rules they must follow.

A Home snapshot is the 8 category icons plus one number per DC card. The rules
(`check_delta`) are pure, so they are unit tested offline:

* one fault adds exactly 1 to the Alarms icon, to its category icon and to its
  DC card, and 0 to every other icon and card (no double counting);
* with several faults, every icon and card moves by the number of faults that
  belong to it;
* after the faults are cleared everything is back at the baseline.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable

#: Alarm-class items (MAJOR and above) move the Alarms icon, their category icon and their
#: DC card. Alert-class items (MINOR and below, e.g. cpu_high, crah_filter_dirty) move ONLY
#: their category icon: the Alarms icon and the DC card do not count them. Confirmed as the
#: intended behaviour by the product owner, 2026-12-09.

#: Home icons: Alarms is the total, the rest are categories.
TONES = ("alarms", "pwr", "cool", "it", "vis", "cap", "sec", "fire")
CATEGORY_TONES = TONES[1:]

#: /sites/overview `rows_alarms_by_group` key -> Home icon.
GROUP_TONE = {"power": "pwr", "cooling_env": "cool", "it_network": "it",
              "visibility": "vis", "capacity": "cap", "security": "sec", "fire": "fire"}

#: Which icon a device type's alarms belong under (the requirement: power faults
#: only under Power, cooling only under Cooling, ...). None = not decided by the
#: design: the count is still checked, and the icon it landed on is reported.
TYPE_TONE: dict[str, str | None] = {
    **dict.fromkeys(("ats", "generator", "ups", "pdu", "rpp", "mcc", "mpp", "switchgear",
                     "transformer", "utility_feed", "energy_monitor"), "pwr"),
    **dict.fromkeys(("chiller", "crah", "cooling_tower", "pump", "valve"), "cool"),
    **dict.fromkeys(("server", "switch", "router", "firewall", "load_balancer",
                     "oob_switch"), "it"),
    "cdu": "cool", "sensor": None, "bacnet_router": None, "modbus_gateway": None,
}


@dataclass(frozen=True)
class HomeCounts:
    tones: dict[str, int]
    sites: dict[str, int]       # DC card alarm count by site code

    def minus(self, base: "HomeCounts") -> "HomeCounts":
        return HomeCounts(
            {k: self.tones.get(k, 0) - base.tones.get(k, 0) for k in TONES},
            {k: self.sites.get(k, 0) - base.sites.get(k, 0) for k in {*self.sites, *base.sites}})


def from_api(overview: dict) -> dict[str, int]:
    """Icon counts from /sites/overview, the figures the UI is built from."""
    t = overview["totals"]
    out = {tone: int(t.get("rows_alarms_by_group", {}).get(group, 0))
           for group, tone in GROUP_TONE.items()}
    out["alarms"] = int(t["rows_alarms"])
    return out


def read_ui(home) -> HomeCounts:
    """Counts as displayed, from a HomePage."""
    return HomeCounts(home.counter_values(),
                      {code: home.site_alarm_count(code) for code in home.site_codes()})


def counts_in_total(response_class: str | None) -> bool:
    """Does an open item of this class move the Alarms icon and the DC card? Alarms only."""
    return response_class == "alarm"


def check_delta(delta: HomeCounts, faults: Iterable[tuple]) -> list[str]:
    """Problems with a change in counts, given the faults injected as (icon, site[, class]).

    class is "alarm" (default) or "alert". Both move their category icon; only an alarm
    moves the Alarms icon and the DC card. An icon of None means the category is not fixed
    by design: such a fault must land on exactly one category icon.
    """
    items = [(f[0], f[1], f[2] if len(f) > 2 else "alarm") for f in faults]
    n_all = len(items)
    n_alarm = sum(1 for _, _, c in items if counts_in_total(c))
    problems: list[str] = []
    if delta.tones["alarms"] != n_alarm:
        problems.append(f"Alarms icon changed by {delta.tones['alarms']:+d}, expected {n_alarm:+d}")

    want = Counter(t for t, _, _ in items if t)
    open_n = sum(1 for t, _, _ in items if not t)
    cat_total = sum(delta.tones[t] for t in CATEGORY_TONES)
    for tone in CATEGORY_TONES:
        got = delta.tones[tone]
        if open_n == 0 and got != want.get(tone, 0):
            problems.append(f"{tone} icon changed by {got:+d}, expected {want.get(tone, 0):+d}")
        elif open_n and got < want.get(tone, 0):
            problems.append(f"{tone} icon changed by {got:+d}, expected at least {want.get(tone, 0):+d}")
    if open_n:
        if cat_total - sum(want.values()) != open_n:
            problems.append(f"{open_n} fault(s) of undecided category moved the category icons "
                            f"by {cat_total - sum(want.values()):+d} in total, expected {open_n:+d}")
    elif cat_total != n_all:
        problems.append(f"category icons changed by {cat_total:+d} in total, expected {n_all:+d} "
                        "(an item counted under two icons or none)")

    per_site = Counter(s for _, s, c in items if counts_in_total(c))
    for site in sorted({*delta.sites, *per_site}):
        got, exp = delta.sites.get(site, 0), per_site.get(site, 0)
        if got != exp:
            problems.append(f"DC card {site} changed by {got:+d}, expected {exp:+d}")
    return problems


def is_flat(delta: HomeCounts) -> list[str]:
    """Problems if anything differs from the baseline (the clear check)."""
    return check_delta(delta, [])
