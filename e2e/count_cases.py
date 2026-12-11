"""Faults for the Home-count checks: every device type the simulator can fault.

Three routes, all the simulator's own:
  fault  one-click fault in the device's dropdown (POST /devices/{id}/fault)
  plant  a BACnet alarm point forced on a plant device (POST /bacnet/plant/overrides),
         released with value null; chillers, CRAHs, CDUs, towers, pumps, valves
  sensor a lie on a measured point (POST /faults/sensor); the transformer

Names were read from the deployed simulator on 2026-12-09 (tools/discover_faults.py and
GET /bacnet/plant/overrides, GET /faults/points). Faults scoped to an outlet or a bank
are left out: they need an instance number.

`alarm_type` is the platform alarm the fault should raise. Where it is None the rule is
not known (or none exists); the count is still checked. Names were matched to the rule
names in /alarm-rules and are confirmed by the case's first live run.

A case marked `plant` can move the plant, cascade to devices behind it, or is a
life-safety event; it runs only with E2E_ALLOW_PLANT=1.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from . import inventory as inv
from .catalog import Clear, FaultCase, Inject
from .counts import TYPE_TONE


@dataclass(frozen=True)
class CountCase:
    id: str
    device_type: str
    fault: str                          # fault key, plant point, or sensor point
    route: str = "fault"                # fault | plant | sensor
    alarm_type: str | None = None
    icon: str = "auto"                  # "auto": by device type; "?": not fixed by design
    plant: bool = False                 # may cascade, or life safety
    needs_redundant_power: bool = False
    value: Any = 1                      # plant: the value forced
    params: dict = field(default_factory=dict)   # sensor: {"bias": 60.0}
    model: str | None = None            # pin the device's vendor model (the sweep)
    within_s: int = 300                 # for the alarm to appear on the platform
    clear_s: int = 300

    @property
    def tone(self) -> str | None:
        return TYPE_TONE.get(self.device_type) if self.icon == "auto" else (
            None if self.icon == "?" else self.icon)

    def as_fault_case(self) -> FaultCase:
        """The picker's input: it needs the type, whether the fault must be on the menu, and power."""
        kind = "fault" if self.route == "fault" else "sensor"
        return FaultCase(id=self.id, title=f"{self.fault} on a {self.device_type}",
                         device_type=self.device_type, inject=Inject(kind, self.fault),  # type: ignore[arg-type]
                         expects=(), clear=Clear("undo"),
                         needs_redundant_power=self.needs_redundant_power)


def _rows(dtype: str, short: str, rows: tuple[tuple[str, str | None], ...], *, route: str = "fault",
          plant: bool = False, start: int = 1, **kw: Any) -> list[CountCase]:
    return [CountCase(f"CNT-{short}-{i:02d}", dtype, f, route=route, alarm_type=a, plant=plant, **kw)
            for i, (f, a) in enumerate(rows, start)]


CASES: tuple[CountCase, ...] = tuple(
    # ===================================================== power (icon: Power)
    _rows("ats", "ATS", (("ats_not_in_auto", "ats_not_in_auto"),
                         ("ats_fail_transfer", "ats_fail_to_transfer"),
                         ("ats_source_lost", None)))
    + _rows("generator", "GEN", (("gen_fail_start", None), ("gen_low_fuel", "generator_low_fuel"),
                                 ("gen_low_coolant", "generator_low_coolant"),
                                 ("gen_battery_fail", "generator_battery_failure"),
                                 ("gen_xfer_fault", "generator_transfer_switch"),
                                 ("gen_over_temp", "generator_temp_high")))
    + _rows("ups", "UPS", (("ups_overload", "ups_output_overload"), ("ups_on_battery", None),
                           ("ups_low_battery", "ups_battery_low"), ("ups_bypass", None),
                           ("ups_fan_fail", "fan_failure"), ("ups_batt_fail", "battery_failure"),
                           ("ups_batt_disc", None), ("ups_charger_fail", "charger_failure"),
                           ("ups_rect_fail", "rectifier_failure"), ("ups_phase_fail", "ups_phase_failure"),
                           ("ups_vin_high", None), ("ups_vin_low", None), ("ups_freq_out", None),
                           ("ups_batt_health", None)))
    + _rows("pdu", "PDU", (("pdu_load_high", "power_load_high"), ("pdu_volt_high", None),
                           ("pdu_volt_low", None), ("pdu_imbalance", None), ("pdu_pf_low", None),
                           ("pdu_temp_high", None), ("pdu_humid_high", None)))
    + _rows("pdu", "PDU", (("pdu_breaker_trip", None), ("pdu_ground_fault", None),
                           ("pdu_outlet_off", None), ("pdu_smoke", None)), plant=True, start=8)
    + _rows("mcc", "MCC", (("mcc_breaker_trip", None),), plant=True)
    + _rows("mpp", "MPP", (("mpp_breaker_trip", None),), plant=True)
    + _rows("switchgear", "SWG", (("swgr_breaker_trip", None), ("swgr_bus_fault", None)), plant=True)
    + _rows("utility_feed", "UTL", (("utility_loss", None),), plant=True)
    + _rows("transformer", "TX", (("xfmr_hotspot_c", None),), route="sensor", params={"bias": 60.0})
    # ===================================================== cooling (icon: Cooling)
    # CRAH: one unit of 32; device-level, no cascade expected
    + _rows("crah", "CRAH", (("Alarm_HighTemp", "crah_high_temp"), ("Alarm_AirflowLoss", "crah_airflow_loss"),
                             ("Filter_Dirty", "crah_filter_dirty"), ("Alarm_HighReturnAir", "equipment_alarm")),
            route="plant")
    # plant equipment: forcing these moves the plant (CHW header, pumps, towers)
    + _rows("chiller", "CHL", (("Alarm_HighPressure", "chiller_high_pressure"),
                               ("Alarm_LowEvapTemp", "chiller_low_evap_temp"),
                               ("Alarm_FlowLoss", "chiller_flow_loss"),
                               ("Alarm_HighCHWSupply", None), ("Alarm_CondPressLimit", None)),
            route="plant", plant=True)
    + _rows("cdu", "CDU", (("Alarm_Leak", None), ("Alarm_HighSupplyTemp", None),
                           ("Alarm_PumpFault", "pump_fault"), ("Alarm_LowFlow", "pump_low_flow")),
            route="plant", plant=True)
    + _rows("pump", "PMP", (("Alarm_Fault", "pump_fault"), ("Alarm_LowFlow", "pump_low_flow")),
            route="plant", plant=True)
    + _rows("valve", "VLV", (("Alarm_ActuatorFault", "valve_actuator_fault"),), route="plant", plant=True)
    + _rows("cooling_tower", "CT", (("Alarm_HighVibration", "tower_high_vibration"),
                                    ("Alarm_LowBasin", "tower_low_basin")), route="plant", plant=True)
    # ===================================================== IT and network (icon: IT)
    + _rows("server", "SRV", (("cpu_high", "cpu_high"), ("memory_high", "memory_high"),
                              ("temp_high", "cpu_temp_critical")))
    # a PSU failure is power-related on an IT device: the design does not say which icon
    + [CountCase("CNT-SRV-04", "server", "psu_fail", alarm_type="psu_failure", icon="?",
                 needs_redundant_power=True)]
    + [CountCase(f"CNT-{s}-01", t, "cpu_high", alarm_type="cpu_high")
       for t, s in (("switch", "SW"), ("router", "RT"), ("firewall", "FW"),
                    ("load_balancer", "LB"), ("oob_switch", "OOB"))]
    + [CountCase("CNT-CDU-05", "cdu", "psu_fail", alarm_type="psu_failure", icon="?",
                 needs_redundant_power=True)]
    # ===================================================== sensors: the icon follows the reading
    + _rows("sensor", "SNS", (("door_held_open", "door_held_open"), ("ambient_high", None),
                              ("humidity_high", None)))
    + _rows("sensor", "SNS", (("smoke_alert", "smoke_alert"), ("smoke_fire1", None), ("smoke_fire2", None),
                              ("asd_flow_fault", None), ("gas_abort_held", None), ("h2_buildup", None)),
            plant=True, start=4)
)

BY_ID = {c.id: c for c in CASES}
assert len(BY_ID) == len(CASES), "duplicate count case id"

#: Types the simulator offers no way to fault: no dropdown fault, no plant override,
#: no sensor point (checked 2026-12-09). They have no case; the reason is the test.
NOT_FAULTABLE: dict[str, str] = {
    "rpp": "no dropdown fault, no override, no sensor points",
    "energy_monitor": "no dropdown fault, no override, no sensor points",
    "bacnet_router": "no dropdown fault, no override, no sensor points; the platform has no alarm rule for it",
    "modbus_gateway": "no dropdown fault, no override, no sensor points; the platform has no alarm rule for it",
}

#: The multi-fault case: different categories and devices, so an alarm counted
#: twice or under the wrong icon shows up as a wrong change.
MULTI = ("CNT-ATS-01", "CNT-GEN-02", "CNT-SRV-01")
#: The same for the Cooling icon: three CRAH alarms on three different units.
MULTI_COOLING = ("CNT-CRAH-01", "CNT-CRAH-02", "CNT-CRAH-03")


def _sweep() -> tuple[CountCase, ...]:
    """The first non-plant fault of each faultable type, once per vendor model of that type.

    A model whose device does not offer the fault is skipped at run time (the sensors differ
    by model). Plant cases are not swept: they need E2E_ALLOW_PLANT=1 and move the plant.
    """
    out: list[CountCase] = []
    done: set[str] = set()
    for c in CASES:
        if c.plant or c.device_type in done:
            continue
        done.add(c.device_type)
        for m in inv.BY_KEY[c.device_type].models:
            out.append(replace(c, id=f"SWEEP-{c.device_type}-{m.name}", model=m.name))
    return tuple(out)


SWEEP: tuple[CountCase, ...] = _sweep()
