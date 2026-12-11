"""Simulator REST client: devices, faults, wear, sensor faults, links, traps.

Endpoints are the ones the simulator's own menu calls (spectraSIM api/routers).
Login is rate-limited per source address (5 tries, then a growing wait), so a
session logs in once and reuses the 12 h token.
"""

from __future__ import annotations

from typing import Any

import httpx


class SimError(RuntimeError):
    pass


class SimClient:
    def __init__(self, base_url: str, user: str, password: str, *, verify: bool = True):
        self._user, self._password = user, password
        self.http = httpx.Client(base_url=f"{base_url.rstrip('/')}/api", timeout=30.0,
                                 verify=verify)
        self._login()

    # ---------------------------------------------------------------- plumbing
    def _login(self) -> None:
        r = self.http.post("/auth/login", json={"username": self._user, "password": self._password})
        if r.status_code == 429:
            raise SimError("simulator login is rate-limited; wait "
                           f"{r.headers.get('Retry-After', '?')} s before trying again")
        if r.is_error:
            raise SimError(f"simulator login failed: {r.status_code} {r.text[:200]}")
        self.http.headers["Authorization"] = f"Bearer {r.json()['token']}"

    def _req(self, method: str, path: str, **kw: Any) -> Any:
        r = self.http.request(method, path, **kw)
        if r.status_code == 401:
            self._login()
            r = self.http.request(method, path, **kw)
        if r.is_error:
            raise SimError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else {}

    def close(self) -> None:
        self.http.close()

    # ---------------------------------------------------------------- devices
    def devices(self, *device_types: str) -> list[dict]:
        params = {"device_type": ",".join(device_types)} if device_types else {}
        return self._req("GET", "/devices", params=params)["devices"]

    def device(self, device_id: str) -> dict:
        return self._req("GET", f"/devices/{device_id}")

    def links(self, layer: str = "production") -> list[dict]:
        return self._req("GET", "/topology/links", params={"layer": layer})["links"]

    def power_cords(self, device_id: str) -> int:
        return sum(1 for l in self.links("power") if device_id in (l["src_id"], l["dst_id"]))

    # ---------------------------------------------------------------- one-click faults
    def faults(self, device_id: str) -> dict:
        """{"available": [...], "active": ["cpu_high", ...], "events": [...]?}"""
        return self._req("GET", f"/devices/{device_id}/faults")

    def start_fault(self, device_id: str, fault: str, instance: int | None = None) -> dict:
        body: dict[str, Any] = {"fault": fault, "action": "start"}
        if instance is not None:
            body["instance"] = instance
        return self._req("POST", f"/devices/{device_id}/fault", json=body)

    def clear_fault(self, device_id: str, fault: str, instance: int | None = None) -> dict:
        body: dict[str, Any] = {"fault": fault, "action": "clear"}
        if instance is not None:
            body["instance"] = instance
        return self._req("POST", f"/devices/{device_id}/fault", json=body)

    # ---------------------------------------------------------------- plant point overrides
    def plant_overrides(self, device_id: str) -> dict:
        """{"device", "overrides": {point: value}, "couplings": {point: store|engine|lost}}.
        Ask by device ID: by name the couplings are not listed."""
        return self._req("GET", "/bacnet/plant/overrides", params={"device": device_id})

    def set_plant_override(self, device_id: str, point: str, value: Any) -> dict:
        """Force a BACnet plant point (an alarm bit, a running state). value=None releases it."""
        return self._req("POST", "/bacnet/plant/overrides",
                         json={"device": device_id, "point": point, "value": value})

    # ---------------------------------------------------------------- wear and sensor faults
    def start_degradation(self, device_id: str, kind: str, rate_per_h: float,
                          target: float, campaign: str | None = None) -> dict:
        return self._req("POST", "/faults/degradation", json={
            "device": device_id, "kind": kind, "rate_per_h": rate_per_h, "target": target,
            "campaign": campaign})

    def start_sensor_fault(self, device_id: str, point: str, **params: Any) -> dict:
        return self._req("POST", "/faults/sensor", json={"device": device_id, "point": point, **params})

    def delete_entry(self, entry_id: str, *, restore: bool = False) -> dict:
        return self._req("DELETE", f"/faults/{entry_id}",
                         params={"restore": "true"} if restore else None)

    def active_entries(self) -> list[dict]:
        return self._req("GET", "/faults")["active"]

    # ---------------------------------------------------------------- links
    def break_link(self, src_id: str, dst_id: str, layer: str = "production") -> dict:
        return self._req("POST", "/topology/links/break",
                         json={"src_id": src_id, "dst_id": dst_id, "layer": layer})

    def restore_link(self, src_id: str, dst_id: str, layer: str = "production") -> dict:
        return self._req("POST", "/topology/links/restore",
                         json={"src_id": src_id, "dst_id": dst_id, "layer": layer})

    def link_broken(self, a: str, b: str, layer: str = "production") -> bool | None:
        for l in self.links(layer):
            if {l["src_id"], l["dst_id"]} == {a, b}:
                return bool(l.get("broken"))
        return None

    # ---------------------------------------------------------------- traps
    def send_trap(self, device_id: str, trap_type: str, **kwargs: Any) -> dict:
        body: dict[str, Any] = {"device_id": device_id, "trap_type": trap_type}
        if kwargs:
            body["kwargs"] = kwargs
        return self._req("POST", "/traps/send", json=body)

    def recent_traps(self, limit: int = 50) -> list[dict]:
        return self._req("GET", "/traps", params={"limit": limit})["traps"]

    # ---------------------------------------------------------------- undo
    def apply_undo(self, undo: dict) -> None:
        """Replay one ledger undo record. Idempotent where the simulator allows."""
        op = undo["op"]
        if op == "clear_fault":
            active = self.faults(undo["device"]).get("active", [])
            if undo["fault"] in active:
                self.clear_fault(undo["device"], undo["fault"], undo.get("instance"))
        elif op == "release_override":
            if undo["point"] in self.plant_overrides(undo["device"]).get("overrides", {}):
                self.set_plant_override(undo["device"], undo["point"], None)
        elif op == "delete_entry":
            try:
                self.delete_entry(undo["id"], restore=undo.get("restore", False))
            except SimError as exc:
                if " 404" not in str(exc):
                    raise
        elif op == "restore_link":
            if self.link_broken(undo["src"], undo["dst"]):
                self.restore_link(undo["src"], undo["dst"])
        elif op == "trap":
            self.send_trap(undo["device"], undo["trap_type"], **undo.get("kwargs", {}))
        elif op == "noop":
            pass
        else:
            raise SimError(f"unknown undo op {op!r}")
