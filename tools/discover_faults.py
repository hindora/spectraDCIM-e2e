"""Read-only: what can each device type be faulted with, and what should the platform raise?

    python tools/discover_faults.py --target faber                      # ats chiller cdu crah
    python tools/discover_faults.py --target faber --types ups pdu

For every model of each type it asks the simulator which one-click faults the
device offers (GET /devices/{id}/faults, nothing is started) and lists the
platform's alarm rules for the type. New catalogue entries are written from
this output, not from memory: a fault name and an alarm type taken from here
are facts about the deployed estate.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from e2e import inventory as inv  # noqa: E402
from e2e.clients import DcimClient, SimClient  # noqa: E402
from e2e.config import load  # noqa: E402


def _s(v: object) -> str:
    return "-" if v is None else str(v)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="faber")
    ap.add_argument("--types", nargs="*", default=["ats", "chiller", "cdu", "crah"])
    a = ap.parse_args()

    s = load(a.target)
    dcim = DcimClient(s.dcim_api_url, s.dcim_user, s.dcim_password, verify=s.verify_tls)
    sim = SimClient(s.sim_url, s.sim_user, s.sim_password, verify=s.verify_tls)
    estate = dcim.all_devices()
    sim_devices = {d["name"]: d for d in sim.devices(*a.types)}
    rules = dcim.alarm_rules()

    for t in a.types:
        dtype = inv.BY_KEY[t]
        print(f"\n## {dtype.label} ({t})\n")
        print("Platform alarm rules:\n")
        print("| alarm_type | severity | class | enabled | detection | metric | threshold |")
        print("|---|---|---|---|---|---|---|")
        for r in sorted((r for r in rules if t in (r["device_types"] or [])),
                        key=lambda r: r["alarm_type"]):
            print(f"| {r['alarm_type']} | {_s(r['severity'])} | {_s(r['decided_class'])} | "
                  f"{r['enabled']} | {_s(r['detection'])} | {_s(r['metric_key'])} | "
                  f"{_s(r['operator'])} {_s(r['threshold'])} |")
        print("\nSimulator faults by model:\n")
        print("| model | device probed | available faults | active now |")
        print("|---|---|---|---|")
        for m in dtype.models:
            dev = next((d for d in inv.devices_of(estate, t, m.name) if d["name"] in sim_devices), None)
            if dev is None:
                print(f"| {m.name} | (not in the simulator) | | |")
                continue
            f = sim.faults(sim_devices[dev["name"]]["id"])
            print(f"| {m.name} | {dev['name']} | {', '.join(map(str, f.get('available', []))) or '-'} | "
                  f"{', '.join(map(str, f.get('active', []))) or '-'} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
