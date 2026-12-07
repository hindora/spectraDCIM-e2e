"""Server faults: one-click, wear, sensor faults, cable break. See docs/test-plan.md §4.1."""

from __future__ import annotations

import pytest

from e2e.catalog import SERVER_CASES
from e2e.params import params

pytestmark = pytest.mark.inject


@pytest.mark.parametrize("case", params(c for c in SERVER_CASES if c.inject.kind != "trap"))
def test_server_fault(case, run_case):
    run_case(case)
