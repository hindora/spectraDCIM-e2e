"""Device page (`/devices/:id`): only what the inventory test needs."""

from __future__ import annotations

from playwright.sync_api import Page, expect


class DevicePage:
    def __init__(self, page: Page, base_url: str):
        self.page = page
        self.base_url = base_url.rstrip("/")

    def goto(self, device_id: str, name: str, timeout_ms: int = 45_000) -> "DevicePage":
        self.page.goto(f"{self.base_url}/devices/{device_id}")
        # The frontend has no test ids; the device name is the one stable text.
        # Not exact: the name sits inside a larger element on this page.
        expect(self.page.get_by_text(name).first).to_be_visible(timeout=timeout_ms)
        return self
