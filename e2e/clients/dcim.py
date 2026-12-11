"""DCIM platform REST client: devices, alarms, Home totals.

Login: POST /api/v1/login -> {"token"}; the JWT lives 60 min, so a 401
re-logs in (long cases outlive one token).
"""

from __future__ import annotations

from typing import Any

import httpx

OPEN_STATES = ("ACTIVE", "ACKNOWLEDGED")


class DcimError(RuntimeError):
    pass


class DcimClient:
    def __init__(self, api_url: str, user: str, password: str, *, verify: bool = True):
        self._user, self._password = user, password
        self.http = httpx.Client(base_url=api_url.rstrip("/"), timeout=30.0, verify=verify)
        self.token = ""
        self._login()

    def _login(self) -> None:
        r = self.http.post("/login", json={"username": self._user, "password": self._password})
        if r.is_error:
            raise DcimError(f"platform login failed: {r.status_code} {r.text[:200]}")
        self.token = r.json()["token"]
        self.http.headers["Authorization"] = f"Bearer {self.token}"

    def fresh_token(self) -> str:
        """A token with a full hour left, for a browser context about to start."""
        self._login()
        return self.token

    def _req(self, method: str, path: str, **kw: Any) -> Any:
        r = self.http.request(method, path, **kw)
        if r.status_code == 401:
            self._login()
            r = self.http.request(method, path, **kw)
        if r.is_error:
            raise DcimError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else {}

    def close(self) -> None:
        self.http.close()

    # ---------------------------------------------------------------- devices
    def devices(self, device_type: str, *, status: str | None = "ONLINE",
                datacenter: str | None = None, limit: int = 500) -> list[dict]:
        params: dict[str, Any] = {"device_type": device_type, "limit": limit}
        if status:
            params["status"] = status
        if datacenter:
            params["datacenter"] = datacenter
        return self._req("GET", "/devices", params=params)["items"]

    def all_devices(self, page: int = 500) -> list[dict]:
        """Every device in every state: the whole estate, for inventory checks."""
        out: list[dict] = []
        while True:
            chunk = self._req("GET", "/devices", params={"limit": page, "offset": len(out)})["items"]
            out += chunk
            if len(chunk) < page:
                return out

    def device(self, device_id: str) -> dict:
        return self._req("GET", f"/devices/{device_id}")

    def device_by_name(self, name: str) -> dict | None:
        items = self._req("GET", "/devices", params={"search": name, "limit": 50})["items"]
        exact = [d for d in items if d["name"] == name]
        return exact[0] if exact else None

    # ---------------------------------------------------------------- alarms
    def alarms(self, device_id: str, *, states: tuple[str, ...] = OPEN_STATES,
               include_symptoms: bool = True) -> list[dict]:
        params: list[tuple[str, Any]] = [("device_id", device_id), ("limit", 200),
                                         ("include_symptoms", str(include_symptoms).lower())]
        params += [("state", s) for s in states]
        return self._req("GET", "/alarms", params=params)["items"]

    def alarm(self, alarm_id: str) -> dict:
        return self._req("GET", f"/alarms/{alarm_id}")

    def acknowledge(self, alarm_id: str, note: str = "e2e") -> dict:
        return self._req("POST", f"/alarms/{alarm_id}/acknowledge", json={"note": note})

    def clear(self, alarm_id: str) -> dict:
        return self._req("POST", f"/alarms/{alarm_id}/clear")

    def alarm_rules(self) -> list[dict]:
        return self._req("GET", "/alarm-rules", params={"limit": 1000})["items"]

    # ---------------------------------------------------------------- home / platform
    def sites_overview(self) -> dict:
        return self._req("GET", "/sites/overview")

    def platform_state(self) -> dict:
        return self._req("GET", "/sites/platform/state")
