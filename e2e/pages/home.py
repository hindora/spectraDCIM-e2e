"""Home page: alarm strip counters, sites table, trust banner.

Selectors from frontend/src/features/home/Home.tsx and components/TrustBanner.tsx.
The frontend has no data-testid attributes; these are its stable classes,
roles and labels.
"""

from __future__ import annotations

import re

from playwright.sync_api import Locator, Page, expect

from .alarm_panel import AlarmPanel


class HomePage:
    def __init__(self, page: Page, base_url: str):
        self.page = page
        self.base_url = base_url.rstrip("/")

    # ---------------------------------------------------------------- navigation
    def goto(self) -> "HomePage":
        self.page.goto(f"{self.base_url}/")
        expect(self.page.locator("section.alert-strip")).to_be_visible()
        return self

    def refresh_data(self) -> None:
        """The footer Refresh button refetches every query (no page reload)."""
        self.page.get_by_role("button", name="Refresh").click()

    # ---------------------------------------------------------------- strip
    def counter(self, tone: str) -> Locator:
        """tone: alarms (total), pwr, cool, it, vis, cap, sec, fire."""
        return self.page.locator(f"div.alert-counter.cat-{tone}")

    def counter_value(self, tone: str) -> int:
        txt = self.counter(tone).locator("button.face span.n").first.inner_text()
        m = re.search(r"\d[\d,]*", txt)
        return int(m.group().replace(",", "")) if m else 0

    def counter_values(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for c in self.page.locator("section.alert-strip div.alert-counter").all():
            cls = c.get_attribute("class") or ""
            m = re.search(r"\bcat-(\w+)", cls)
            if m:
                txt = c.locator("button.face span.n").first.inner_text()
                n = re.search(r"\d[\d,]*", txt)
                out[m.group(1)] = int(n.group().replace(",", "")) if n else 0
        return out

    def open_alarms_panel(self) -> AlarmPanel:
        """The total counter: alarms only, every category."""
        self.counter("alarms").locator("button.face").click()
        return AlarmPanel(self.page).wait_open()

    # ---------------------------------------------------------------- sites table
    def site_row(self, site_code: str) -> Locator:
        return self.page.locator("table.sites-table tbody tr").filter(
            has=self.page.locator("span.site-cell span.name", has_text=re.compile(rf"^{re.escape(site_code)}$")))

    def site_alm_tile(self, site_code: str) -> Locator:
        return self.site_row(site_code).locator("button.ind.alarms")

    def site_alarm_count(self, site_code: str) -> int:
        """The number on a DC card's alarm tile; an empty tile means 0."""
        txt = self.site_alm_tile(site_code).first.inner_text()
        m = re.search(r"\d[\d,]*", txt)
        return int(m.group().replace(",", "")) if m else 0

    def site_codes(self) -> list[str]:
        names = self.page.locator("table.sites-table tbody tr span.site-cell span.name")
        return [n.inner_text().strip() for n in names.all()]

    # ---------------------------------------------------------------- banner
    def trust_state(self) -> str | None:
        """'Monitoring blind' / 'impaired' / 'degraded' / 'Live updates paused', or None."""
        b = self.page.locator("div.trust-banner span.tb-state")
        return b.inner_text().strip() if b.count() and b.is_visible() else None
