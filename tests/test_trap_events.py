"""One-off SNMP trap events on servers and network gear. See docs/test-plan.md §4.3."""

from __future__ import annotations

import pytest

from e2e.catalog import ALL_CASES
from e2e.params import params

pytestmark = pytest.mark.inject


@pytest.mark.parametrize("case", params(c for c in ALL_CASES if c.inject.kind == "trap"))
def test_trap_event(case, run_case):
    run_case(case)
