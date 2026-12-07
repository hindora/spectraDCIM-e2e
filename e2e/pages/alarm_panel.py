"""The alarm panel: a bottom sheet over Home (features/home/AlarmPanel.tsx).

`/alarms` redirects to Home; the panel opens from a strip counter, from a
site/room cell, or directly with `/?room=<room_id>` (scoped to one room,
alarms AND alerts). The Live tab lists causes and stand-alone alarms only:
a folded alarm is counted in its parent's "Alarms inside", never a row.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from playwright.sync_api import Locator, Page, expect

from .alarm_detail import AlarmDetail

DIALOG = "div.sheet-scrim[role='dialog']"


@dataclass
class BoardRow:
    name: str            # "<device>: <Condition>" or "Link down: A ↔ B"
    severity: str        # chip text, e.g. CRITICAL
    cls: str | None      # ALARM / ALERT (column hidden on an alarms-only panel)
    device: str
    status: str | None   # History only: Unacknowledged / Acknowledged / Cleared


class AlarmPanel:
    def __init__(self, page: Page):
        self.page = page
        self.root = page.locator(DIALOG)

    # ---------------------------------------------------------------- open / close
    @classmethod
    def open_for_room(cls, page: Page, base_url: str, room_id: str) -> "AlarmPanel":
        page.goto(f"{base_url.rstrip('/')}/?room={room_id}")
        return cls(page).wait_open()

    def wait_open(self) -> "AlarmPanel":
        expect(self.root).to_be_visible()
        self.wait_loaded()
        return self

    def close(self) -> None:
        self.root.locator("button.close[aria-label='Close']").click()
        expect(self.root).to_be_hidden()

    def wait_loaded(self) -> None:
        """Skeleton rows stand where figures are while a switch is waiting."""
        expect(self.root.locator("tr.sk-row")).to_have_count(0)

    # ---------------------------------------------------------------- controls
    def tab(self, name: str) -> None:
        """'Live' or 'History'."""
        self.root.get_by_role("tab", name=name).click()
        expect(self.root.get_by_role("tab", name=name)).to_have_attribute("aria-selected", "true")
        self.wait_loaded()

    def search(self, text: str) -> None:
        box = self.root.get_by_label("Search causes, devices and rooms")
        box.fill(text)
        box.press("Enter")
        self.wait_loaded()

    def count(self) -> int:
        txt = self.root.locator("header.sheet-head span.count").inner_text()
        m = re.search(r"\d[\d,]*", txt)
        return int(m.group().replace(",", "")) if m else 0

    def empty_text(self) -> str | None:
        p = self.root.locator("p.muted")
        return p.first.inner_text().strip() if p.count() else None

    # ---------------------------------------------------------------- rows
    def rows(self) -> Locator:
        return self.root.locator("table.board-table tbody tr:not(.sk-row)")

    def find_rows(self, *, devices: tuple[str, ...], label: str | None) -> Locator:
        """Rows naming any of `devices` and, if given, the condition label."""
        loc = self.rows().filter(has_text=re.compile("|".join(re.escape(d) for d in devices)))
        if label:
            loc = loc.filter(has_text=re.compile(re.escape(label), re.I))
        return loc

    def read_row(self, row: Locator) -> BoardRow:
        cls = row.locator("span.cls-pill")
        dev = row.locator("a[href^='/devices/']")
        status = None
        cells = row.locator("td")
        if self.root.get_by_role("tab", name="History").get_attribute("aria-selected") == "true":
            status = cells.last.inner_text().strip()
        return BoardRow(
            name=row.locator(".name-cell span.n, .name-cell").first.inner_text().strip(),
            severity=row.locator("span.chip").first.inner_text().strip().upper(),
            cls=cls.first.inner_text().strip().upper() if cls.count() else None,
            device=dev.first.inner_text().strip() if dev.count() else "",
            status=status,
        )

    def open_detail(self, row: Locator) -> AlarmDetail:
        row.locator("button.name-cell").first.click()
        return AlarmDetail(self.page).wait_open()
