"""Read-only: the simulator still offers no way to fault the types we say it cannot.

If it gains one, this fails and names the type: add cases to e2e/count_cases.py and
drop the type from NOT_FAULTABLE. Starts and changes nothing.
"""

from __future__ import annotations

import pytest

from e2e.count_cases import NOT_FAULTABLE

pytestmark = [pytest.mark.smoke, pytest.mark.inventory]


@pytest.mark.parametrize("dtype", sorted(NOT_FAULTABLE))
def test_type_has_no_fault_route(sim, dtype):
    devices = sim.devices(dtype)
    assert devices, f"the simulator has no {dtype}"
    d = devices[0]
    offered = [f["fault"] for f in sim.faults(d["id"]).get("available", [])]
    couplings = sim.plant_overrides(d["id"]).get("couplings", {})
    points = sim._req("GET", "/faults/points", params={"device": d["id"]})
    points = points.get("points", points) if isinstance(points, dict) else points
    assert not offered and not couplings and not points, (
        f"{dtype} can now be faulted (dropdown {offered}, override points {sorted(couplings)}, "
        f"sensor points {len(points)}): add cases to e2e/count_cases.py")
