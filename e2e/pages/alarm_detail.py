"""Alarm detail modal over the panel (features/alarms/AlarmDetail.tsx)."""

from __future__ import annotations

from playwright.sync_api import Page, expect

ROOT = "div.modal-scrim.over-sheet[role='dialog']"


class AlarmDetail:
    def __init__(self, page: Page):
        self.page = page
        self.root = page.locator(ROOT)

    def wait_open(self) -> "AlarmDetail":
        expect(self.root).to_be_visible()
        return self

    @property
    def label(self) -> str:
        """aria-label: '<Humanised type> on <device name>'."""
        return self.root.get_attribute("aria-label") or ""

    @property
    def title(self) -> str:
        return self.root.locator("h3").first.inner_text().strip()

    @property
    def severity(self) -> str:
        return self.root.locator("span.chip").first.inner_text().strip().upper()

    @property
    def cls(self) -> str:
        return self.root.locator("span.cls-pill").first.inner_text().strip().upper()

    @property
    def states(self) -> list[str]:
        """e.g. ['Unacknowledged', 'Active for 2m'] or ['Acknowledged', ...]."""
        return [s.strip() for s in self.root.locator("span.ad-state").all_inner_texts()]

    def acknowledge(self, note: str = "e2e acknowledge") -> None:
        self.root.locator("button.act.primary", has_text="Acknowledge").click()
        form = self.root.locator("form.ad-ack")
        form.locator("#ad-note").fill(note)
        form.locator("button.primary[type='submit']").click()
        expect(self.root.locator("p.ad-ackd")).to_be_visible()

    def close(self) -> None:
        self.root.locator("button.close[aria-label='Close']").click()
        expect(self.root).to_be_hidden()
