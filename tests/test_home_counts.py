"""Home page counts after live faults: Alarms icon, category icon and DC card.

For one fault each must show exactly 1 (no double counting) and the category
icon must be the right one; with several faults every count moves by the faults
that belong to it; after the clear everything returns to the baseline.

Injects live faults: needs --allow-inject. Cases marked `plant` can move the
plant, cascade, or are life-safety events and also need E2E_ALLOW_PLANT=1.
"""

from __future__ import annotations

import pytest

from e2e.count_cases import BY_ID, CASES, MULTI, MULTI_COOLING, SWEEP

pytestmark = [pytest.mark.inject, pytest.mark.counts]

_GROUP = {"pwr": "power", "cool": "cooling", "it": "it"}


def _param(c):
    marks = [getattr(pytest.mark, _GROUP.get(c.tone, "other"))]
    if c.plant:
        marks.append(pytest.mark.plant)
    return pytest.param(c, id=f"{c.id}-{c.device_type}-{c.fault}", marks=marks)


@pytest.mark.parametrize("case", [_param(c) for c in CASES])
def test_single_fault_counts_once(case, run_counts):
    """One fault: Alarms icon +1, its category icon +1 only, its DC card +1 only; cleared -> back."""
    run_counts([case])


@pytest.mark.power
@pytest.mark.it
def test_several_faults_count_each_once(run_counts):
    """An ATS (Power), a generator (Power) and a server (IT): Alarms +3, Power +2, IT +1."""
    run_counts([BY_ID[i] for i in MULTI])


@pytest.mark.cooling
def test_several_cooling_faults_count_each_once(run_counts):
    """Three CRAH alarms on three units: Alarms +3, Cooling +3, nothing else."""
    run_counts([BY_ID[i] for i in MULTI_COOLING])


@pytest.mark.parametrize("case", [
    pytest.param(c, id=f"{c.device_type}:{c.model}",
                 marks=[getattr(pytest.mark, _GROUP.get(c.tone, "other")), pytest.mark.sweep])
    for c in SWEEP])
def test_every_model_counts_once(case, run_counts):
    """Each vendor model of a type (the subtypes): its first safe fault is counted once, cleared, back to baseline."""
    run_counts([case])
