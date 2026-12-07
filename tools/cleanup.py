"""Undo whatever an interrupted run left in the simulator.

    python tools/cleanup.py --target faber            # replay the ledger + e2e-tagged entries
    python tools/cleanup.py --target faber --dry-run  # only list them
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from e2e.clients import SimClient  # noqa: E402
from e2e.config import load  # noqa: E402
from e2e.ledger import Ledger  # noqa: E402
from e2e.scenario import CAMPAIGN  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="faber")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    s = load(a.target)
    led = Ledger(s.ledger_path)
    sim = SimClient(s.sim_url, s.sim_user, s.sim_password, verify=s.verify_tls)
    failed = 0

    for key, rec in led.pending().items():
        print(f"ledger {key} [{rec.get('case')}] {rec['undo']}")
        if a.dry_run:
            continue
        try:
            sim.apply_undo(rec["undo"])
            led.close(key)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAILED: {exc}")

    # The simulator does not keep the campaign tag (seen 2026-12-07: None), so
    # this sweep only finds entries on builds that do; the ledger is the record.
    for e in sim.active_entries():
        if e.get("campaign") != CAMPAIGN:
            continue
        restore = e.get("kind") in ("degradation", "held")
        print(f"sim entry {e.get('id')} {e.get('kind')} on {e.get('device')} (restore={restore})")
        if a.dry_run:
            continue
        try:
            sim.delete_entry(e["id"], restore=restore)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAILED: {exc}")

    print("done" if not failed else f"{failed} undo(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
