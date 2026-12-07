"""Turn catalog cases into pytest params with their markers."""

from __future__ import annotations

from typing import Iterable

import pytest

from .catalog import FaultCase


def params(cases: Iterable[FaultCase]) -> list:
    out = []
    for c in cases:
        marks = [getattr(pytest.mark, m) for m in c.marks]
        marks.append(pytest.mark.server if c.device_type == "server" else pytest.mark.network)
        if c.known_gap:
            # strict=False: a fixed gap shows as XPASS - remove the gap then.
            marks.append(pytest.mark.gap)
            marks.append(pytest.mark.xfail(reason=f"KNOWN GAP: {c.known_gap}", strict=False))
        out.append(pytest.param(c, id=c.id, marks=marks))
    return out
