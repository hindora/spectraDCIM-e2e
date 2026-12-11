"""Choose a quiet device for a case, and match it across simulator and platform.

A device qualifies when:
* the platform sees it ONLINE with no open alarm (so every new alarm is ours);
* it is not in an excluded site (E2E_EXCLUDE_SITES), and is in E2E_SITE if set;
* the simulator has it in service, on the wire, with no fault already active;
* the case's own needs hold: the fault is offered for it, two power cords for
  a PSU failure, an unbroken cable to the right kind of peer for a link break.
Devices are matched by name, which both sides share.
Candidates are rotated by case id, so a run spreads over the estate.
"""

from __future__ import annotations

import os
import zlib
from dataclasses import dataclass

from .catalog import FaultCase
from .clients import DcimClient, SimClient
from .config import Settings


class NoCandidate(Exception):
    """No device in the estate can host this case right now (test is skipped)."""


@dataclass
class Target:
    sim: dict                 # simulator device record
    dcim: dict                # platform DeviceSummary
    peer_sim: dict | None = None
    peer_dcim: dict | None = None

    @property
    def name(self) -> str:
        return self.dcim["name"]

    @property
    def names(self) -> tuple[str, ...]:
        return (self.name,) + ((self.peer_dcim["name"],) if self.peer_dcim else ())

    @property
    def dcim_ids(self) -> tuple[str, ...]:
        return (self.dcim["id"],) + ((self.peer_dcim["id"],) if self.peer_dcim else ())

    @property
    def room_id(self) -> str | None:
        return (self.dcim.get("location") or {}).get("room_id")

    @property
    def site(self) -> str | None:
        return (self.dcim.get("location") or {}).get("datacenter_code")


def _quiet(d: dict, s: Settings) -> bool:
    site = (d.get("location") or {}).get("datacenter_code")
    if site in s.exclude_sites:
        return False
    if s.site and site != s.site:
        return False
    return d.get("active_alarms", 0) == 0 and d.get("status") == "ONLINE"


def pick(case: FaultCase, s: Settings, sim: SimClient, dcim: DcimClient,
         exclude: frozenset[str] = frozenset(), model: str | None = None) -> Target:
    """`exclude`: device names already taken by another fault in the same run.
    `model`: only devices of this vendor model (the per-model sweep)."""
    override = os.environ.get(f"E2E_DEVICE_{case.device_type.upper()}")
    platform = {d["name"]: d for d in dcim.devices(case.device_type)
                if _quiet(d, s) and d["name"] not in exclude and (not model or d.get("model") == model)}
    sim_devs = [d for d in sim.devices(case.device_type)
                if d["name"] in platform
                and d.get("on_wire", True)
                and d.get("lifecycle", "in_service") == "in_service"
                and (not override or d["name"] == override)]
    if not sim_devs:
        raise NoCandidate(f"no quiet ONLINE {case.device_type} found in both simulator and platform")

    sim_devs.sort(key=lambda d: d["name"])
    start = zlib.crc32(case.id.encode()) % len(sim_devs)
    ordered = sim_devs[start:] + sim_devs[:start]

    all_sim = {d["id"]: d for d in sim.devices()} if case.inject.kind == "link" else {}
    links = sim.links("production") if case.inject.kind == "link" else []

    for d in ordered[:25]:                 # bounded: each check is an API call
        f = sim.faults(d["id"])
        if f.get("active"):
            continue
        if case.inject.kind == "fault":
            offered = {a["fault"] for a in f.get("available", [])}
            if case.inject.name not in offered:
                continue
        if case.needs_redundant_power and sim.power_cords(d["id"]) < 2:
            continue
        target = Target(sim=d, dcim=platform[d["name"]])
        if case.inject.kind == "link":
            peer = _peer(d["id"], case.inject.peer_type or "", links, all_sim)
            if not peer:
                continue
            peer_dcim = dcim.device_by_name(peer["name"])
            if not peer_dcim or peer_dcim.get("status") != "ONLINE":
                continue
            target.peer_sim, target.peer_dcim = peer, peer_dcim
        return target
    raise NoCandidate(f"no {case.device_type} meets the needs of {case.id}")


def _peer(dev_id: str, peer_type: str, links: list[dict], devs: dict[str, dict]) -> dict | None:
    for l in sorted(links, key=lambda l: (l["src_id"], l["dst_id"])):
        if l.get("broken"):
            continue
        other = l["dst_id"] if l["src_id"] == dev_id else l["src_id"] if l["dst_id"] == dev_id else None
        if other and devs.get(other, {}).get("device_type") == peer_type:
            return devs[other]
    return None
