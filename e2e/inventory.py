"""The device estate the suite must know about: category, device type, model.

The platform has no separate "subtype" field. What distinguishes variants of a
device type is the vendor model (16 server models, 16 sensor models, ...), so
a model is the subtype here. This file is the registry the inventory tests are
checked against. It was written from the Faber estate on 2026-12-09 (26 types,
69 models, 720 devices). When the estate gains a type or a model,
`tests/test_inventory.py` fails and names the entry to add.

`docs/device-inventory.md` is generated from this file: `python tools/inventory_doc.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class Model:
    vendor: str
    name: str            # the platform's `model` field, exactly


@dataclass(frozen=True)
class DeviceType:
    key: str             # the platform's `device_type`
    category: str        # the platform's `category`
    label: str
    models: tuple[Model, ...]


INVENTORY: tuple[DeviceType, ...] = (
    # ---- it
    DeviceType("server", "it", "Server", (
        Model("Dell Technologies", "Dell PowerEdge R640"),
        Model("Dell Technologies", "Dell PowerEdge R660 DLC"),
        Model("Dell Technologies", "Dell PowerEdge R740"),
        Model("Dell Technologies", "Dell PowerEdge R750"),
        Model("Dell Technologies", "Dell PowerEdge R7525"),
        Model("Dell Technologies", "Dell PowerEdge R760 DLC"),
        Model("Hewlett Packard Enterprise", "HPE ProLiant DL360 Gen10"),
        Model("Hewlett Packard Enterprise", "HPE ProLiant DL380 Gen10"),
        Model("Hewlett Packard Enterprise", "HPE ProLiant DL380 Gen11"),
        Model("IBM", "IBM Power System S922"),
        Model("Lenovo", "Lenovo ThinkSystem SR630 V2"),
        Model("Lenovo", "Lenovo ThinkSystem SR650 V2"),
        Model("Supermicro", "Supermicro SYS-120U-TNR"),
        Model("Supermicro", "Supermicro SYS-121H-TNR LCC"),
        Model("Supermicro", "Supermicro SYS-220U-TNR"),
        Model("Supermicro", "Supermicro SYS-221H-TNR LCC"),
    )),
    # ---- network
    DeviceType("firewall", "network", "Firewall", (
        Model("Palo Alto Networks", "PA-5220"),
    )),
    DeviceType("load_balancer", "network", "Load Balancer", (
        Model("F5 Networks", "BIG-IP i5800"),
    )),
    DeviceType("oob_switch", "network", "OOB Switch", (
        Model("Cisco Systems", "Cisco Catalyst 1000-48T"),
        Model("Cisco Systems", "Cisco Catalyst 9300-48T"),
        Model("Dell Technologies", "Dell N1148T-ON"),
        Model("Dell Technologies", "Dell N3248TE-ON"),
    )),
    DeviceType("router", "network", "Router", (
        Model("Cisco Systems", "Cisco ASR 1001-X"),
        Model("Cisco Systems", "Cisco ISR 4431"),
    )),
    DeviceType("switch", "network", "Switch", (
        Model("Cisco Systems", "Cisco Nexus 93180YC-FX"),
        Model("Cisco Systems", "Cisco Nexus 9364C"),
        Model("Dell Technologies", "Dell S5248F-ON"),
        Model("Dell Technologies", "Dell Z9264F-ON"),
    )),
    # ---- power
    DeviceType("ats", "power", "ATS", (
        Model("ASCO Power Technologies", "ASCO 7000 Series 4000A"),
    )),
    DeviceType("energy_monitor", "power", "Energy Monitor", (
        Model("Verdigris Technologies", "Verdigris EV2-42"),
    )),
    DeviceType("generator", "power", "Generator", (
        Model("Caterpillar", "Caterpillar 3516B"),
    )),
    DeviceType("mcc", "power", "MCC", (
        Model("Eaton", "Eaton Freedom 2100 MCC 1600A"),
    )),
    DeviceType("mpp", "power", "MPP", (
        Model("Eaton", "Eaton Pow-R-Line 3a 150A"),
    )),
    DeviceType("pdu", "power", "PDU", (
        Model("APC by Schneider Electric", "APC AP8953"),
        Model("Raritan", "Raritan PX3-5503U"),
        Model("Raritan", "Raritan PX3-5730V-V2"),
    )),
    DeviceType("rpp", "power", "RPP", (
        Model("APC by Schneider Electric", "APC Galaxy RPP 160A"),
        Model("APC by Schneider Electric", "APC Galaxy RPP 80A"),
    )),
    DeviceType("switchgear", "power", "Switchgear", (
        Model("ASCO Power Technologies", "ASCO 7000 Paralleling Switchgear"),
        Model("Eaton", "Eaton Magnum DS 4000A"),
    )),
    DeviceType("transformer", "power", "Transformer", (
        Model("Schneider Electric", "Schneider Minera 2000kVA ONAN 11/0.415kV"),
    )),
    DeviceType("ups", "power", "UPS", (
        Model("Vertiv (Liebert)", "Vertiv Liebert EXL S1 1200kVA"),
    )),
    DeviceType("utility_feed", "power", "Utility Feed", (
        Model("Schneider Electric", "Schneider PowerLogic ION9000"),
    )),
    # ---- cooling
    DeviceType("cdu", "cooling", "CDU", (
        Model("CoolIT Systems", "CoolIT CHx80"),
    )),
    DeviceType("chiller", "cooling", "Chiller", (
        Model("Carrier", "Carrier 19DV 800kW"),
    )),
    DeviceType("cooling_tower", "cooling", "Cooling Tower", (
        Model("Baltimore Aircoil Company", "BAC PT2 Series"),
    )),
    DeviceType("crah", "cooling", "CRAH", (
        Model("APC by Schneider Electric", "APC InRow RC 300mm 30kW"),
        Model("Vertiv (Liebert)", "Vertiv Liebert PCW 100kW"),
    )),
    DeviceType("pump", "cooling", "Pump", (
        Model("Grundfos", "Grundfos NB 100-200"),
        Model("Grundfos", "Grundfos TP 100-360"),
    )),
    DeviceType("valve", "cooling", "Valve", (
        Model("Belimo", "Belimo PR..A-BAC"),
    )),
    # ---- environment
    DeviceType("sensor", "environment", "Sensor", (
        Model("Vertiv (Liebert)", "Plant Aspirating Smoke Detector"),
        Model("Vertiv (Liebert)", "Plant Battery Temperature"),
        Model("Vertiv (Liebert)", "Plant CHW Flow Meter"),
        Model("Vertiv (Liebert)", "Plant CHW Return Temp"),
        Model("Vertiv (Liebert)", "Plant CHW Supply Temp"),
        Model("Vertiv (Liebert)", "Plant CT Basin Temp"),
        Model("Vertiv (Liebert)", "Plant CW Return Temp"),
        Model("Vertiv (Liebert)", "Plant CW Supply Temp"),
        Model("Vertiv (Liebert)", "Plant Door Contact"),
        Model("Vertiv (Liebert)", "Plant Fire Alarm Panel"),
        Model("Vertiv (Liebert)", "Plant Gas Release Panel"),
        Model("Vertiv (Liebert)", "Plant Hydrogen Detector"),
        Model("Vertiv (Liebert)", "Plant Room Air T/RH"),
        Model("Vertiv (Liebert)", "Plant Tank Level Transmitter"),
        Model("Raritan", "Raritan DPX2-T1"),
        Model("Raritan", "Raritan DPX2-T1H1"),
    )),
    # ---- facility
    DeviceType("bacnet_router", "facility", "BACnet Router", (
        Model("Loytec", "LOYTEC LINX-151"),
    )),
    DeviceType("modbus_gateway", "facility", "Modbus Gateway", (
        Model("Moxa", "Moxa MGate MB3480"),
    )),
)

BY_KEY: dict[str, DeviceType] = {t.key: t for t in INVENTORY}
CATEGORIES: tuple[str, ...] = tuple(dict.fromkeys(t.category for t in INVENTORY))
#: (type key, model name) for every registered model: one test each.
MODEL_IDS: tuple[tuple[str, str], ...] = tuple(
    (t.key, m.name) for t in INVENTORY for m in t.models)


# ------------------------------------------------------------- checks on a device list
# Pure functions over the platform's device dicts, so they are unit tested offline.

def unregistered_types(devices: Iterable[dict]) -> list[str]:
    return sorted({d["device_type"] for d in devices} - BY_KEY.keys())


def unregistered_models(devices: Iterable[dict]) -> list[tuple[str, str]]:
    """(type, model) pairs on the platform that the registry does not list."""
    known = set(MODEL_IDS)
    return sorted({(d["device_type"], d["model"]) for d in devices
                   if d["device_type"] in BY_KEY} - known)


def devices_of(devices: Iterable[dict], type_key: str, model: str | None = None) -> list[dict]:
    return [d for d in devices if d["device_type"] == type_key
            and (model is None or d["model"] == model)]


def duplicate_names(devices: Iterable[dict]) -> list[str]:
    seen: set[str] = set()
    dup: set[str] = set()
    for d in devices:
        (dup if d["name"] in seen else seen).add(d["name"])
    return sorted(dup)


def without_location(devices: Iterable[dict]) -> list[str]:
    """Names of devices that sit in no datacenter or room."""
    return sorted(d["name"] for d in devices
                  if not (d.get("location") or {}).get("datacenter_code")
                  or not (d.get("location") or {}).get("room_name"))
