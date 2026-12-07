"""Switch, router, firewall, load balancer and OOB switch faults. See docs/test-plan.md §4.2."""

from __future__ import annotations

import pytest

from e2e.catalog import NETWORK_CASES
from e2e.params import params

pytestmark = pytest.mark.inject


@pytest.mark.parametrize("case", params(c for c in NETWORK_CASES if c.inject.kind != "trap"))
def test_network_fault(case, run_case):
    run_case(case)
