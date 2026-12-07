"""Polling with a deadline. Every wait in the suite goes through here."""

from __future__ import annotations

import time
from typing import Callable, TypeVar

T = TypeVar("T")


class WaitTimeout(AssertionError):
    """A condition was not met in time. An AssertionError, so pytest reports a failure."""


def wait_until(fn: Callable[[], T], timeout_s: float, *, interval_s: float = 5.0,
               desc: str = "condition") -> T:
    """Call `fn` until it returns something truthy; return that value.

    Exceptions inside `fn` count as "not yet" (a 502 during a restart should
    not fail a 4-minute wait); the last one is reported on timeout.
    """
    deadline = time.monotonic() + timeout_s
    last_exc: Exception | None = None
    last_val: object = None
    while True:
        try:
            last_val = fn()
            if last_val:
                return last_val  # type: ignore[return-value]
        except Exception as exc:          # noqa: BLE001 - reported on timeout
            last_exc = exc
        if time.monotonic() >= deadline:
            detail = f"; last error: {last_exc!r}" if last_exc else f"; last value: {last_val!r}"
            raise WaitTimeout(f"{desc}: not met within {timeout_s:.0f} s{detail}")
        time.sleep(min(interval_s, max(0.0, deadline - time.monotonic())) or interval_s)


def hold_true(fn: Callable[[], bool], duration_s: float, *, interval_s: float = 15.0,
              desc: str = "condition") -> None:
    """Assert `fn` stays true for the whole duration (negative cases)."""
    deadline = time.monotonic() + duration_s
    while time.monotonic() < deadline:
        if not fn():
            raise AssertionError(f"{desc}: stopped holding after "
                                 f"{duration_s - (deadline - time.monotonic()):.0f} s")
        time.sleep(interval_s)
