"""Every fault under test, what to inject, what the platform must do.

One `FaultCase` per (fault, device type). The scenario runner turns each one
into a test; adding a fault means adding an entry here, nothing else.

Expected values are traced from the platform's design, not observed:
alarm rule seeds (backend/alembic 0006, 0025, 0036, 0038, 0115, 0135), trap
mapping (contracts/mappings/snmp/traps.yaml), the class table (0147) and the
simulator's fault map (spectraSIM api/routers/devices.py FAULT_MAP,
core/trap_rules.py). See docs/test-plan.md for the reasoning per case.
Rules are editable at runtime: a live rule that differs fails here, on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Literal

# --------------------------------------------------------------------- shapes

InjectKind = Literal["fault", "degradation", "sensor", "link", "trap"]
ClearKind = Literal["undo", "trap", "hand", "age"]

#: Default deadlines in seconds by detection path (scaled by E2E_TIMEOUT_SCALE).
TRAP_S = 90          # SNMP trap -> collector -> alarm row
REDFISH_S = 240      # Redfish 60 s poll, dwell 2 samples, plus collector slack
SUSTAINED_S = 480    # sim HighCPUSustained needs 300 s above 90 %
WEAR_S = 900         # die temperature follows the paste with a 150 s time constant
AGE_RESTART_S = 900 + 180
AGE_TRAP_S = 1800 + 180


@dataclass(frozen=True)
class Inject:
    kind: InjectKind
    #: fault key, degradation kind, sensor point, or trap type
    name: str
    params: dict = field(default_factory=dict)
    #: for kind="link": device type of the far end of the cable to break
    peer_type: str | None = None


@dataclass(frozen=True)
class Expect:
    alarm_type: str
    severity: str                       # as stored: CRITICAL MAJOR MINOR WARNING INFO
    response_class: Literal["alarm", "alert"]
    within_s: int = TRAP_S
    #: False when the platform folds it under another alarm (a symptom, or the
    #: later end of a link): it is counted inside the parent's row, not shown.
    own_row: bool = True


@dataclass(frozen=True)
class Clear:
    kind: ClearKind
    within_s: int = 180
    #: for kind="trap": the clearing trap to send
    trap: str | None = None


@dataclass(frozen=True)
class FaultCase:
    id: str
    title: str
    device_type: str
    inject: Inject
    #: Alarms that must open. Empty = a negative case: nothing may open.
    expects: tuple[Expect, ...]
    clear: Clear
    #: Alarm types that MAY also open without failing the case (symptoms that
    #: the platform folds, combined traps).
    allowed: tuple[str, ...] = ()
    #: How long a negative case watches for a false alarm.
    observe_s: int = 0
    #: Set when the platform has no path to the behaviour an operator needs:
    #: the case asserts that need and is reported xfail with this reason.
    known_gap: str | None = None
    #: Exercise the acknowledge flow in the UI on this case.
    ack: bool = False
    #: Extra pytest markers (slow, ...).
    marks: tuple[str, ...] = ()
    #: Device must have at least two power cords (fault would take it dark).
    needs_redundant_power: bool = False
    #: Compute expectations from the device's readings before injection
    #: (sim device dict -> expectations); None means use `expects`.
    expects_for: Callable[[dict], tuple[Expect, ...]] | None = None

    @property
    def family(self) -> str:
        return self.id.split("-")[0]


# ------------------------------------------------------------------ helpers

SERVER = "server"
NETWORK_TYPES = ("switch", "router", "firewall", "load_balancer", "oob_switch")
SHORT = {"switch": "SW", "router": "RT", "firewall": "FW",
         "load_balancer": "LB", "oob_switch": "OOB", "server": "SRV"}


def _cpu_high(dt: str, n: int) -> FaultCase:
    return FaultCase(
        id=f"{SHORT[dt]}-CPU-{n:02d}", title=f"CPU High on a {dt}", device_type=dt,
        inject=Inject("fault", "cpu_high"),
        # sim ramps cpu_usage to 93 %, trap HighCPU (>90) -> cpu_high, an ALERT
        # (class row 0147), so stored MINOR at most.
        expects=(Expect("cpu_high", "MINOR", "alert"),),
        # if the test host is slow and the fault outlives 300 s, the sim also
        # sends HighCPUSustained -> cpu_saturated
        allowed=("cpu_saturated",),
        clear=Clear("undo", within_s=180),   # cpuNormal trap below 70 %
    )


def _cpu_sustained(dt: str, n: int) -> FaultCase:
    return FaultCase(
        id=f"{SHORT[dt]}-CPU-{n:02d}", title=f"CPU High held 5 min on a {dt}",
        device_type=dt, inject=Inject("fault", "cpu_high"),
        expects=(
            # cpu_saturated has no class row -> follows severity -> ALARM
            Expect("cpu_saturated", "CRITICAL", "alarm", within_s=SUSTAINED_S),
            # the milder limit on the same reading folds under the worse one
            Expect("cpu_high", "MINOR", "alert", own_row=False),
        ),
        clear=Clear("undo", within_s=240),
        marks=("slow",),
    )


def _memory_high(dt: str, n: int) -> FaultCase:
    return FaultCase(
        id=f"{SHORT[dt]}-MEM-{n:02d}", title=f"Memory High on a {dt}", device_type=dt,
        inject=Inject("fault", "memory_high"),
        # sim ramps to 88 %: trap HighMemory (>85). The poll rule (>90) is
        # never crossed, so the trap is the only path. ALERT (0147).
        expects=(Expect("memory_high", "MINOR", "alert"),),
        clear=Clear("undo", within_s=240),   # memoryNormal trap below 70 %
    )


def _temp_high(dt: str, n: int, ack: bool = False) -> FaultCase:
    redfish = dt == SERVER
    return FaultCase(
        id=f"{SHORT[dt]}-TMP-{n:02d}", title=f"Temperature High on a {dt}",
        device_type=dt, inject=Inject("fault", "temp_high"),
        # sim ramps cpu_temp to 93 C: trap temperatureAlert -> cpu_temp_critical
        # (CRITICAL, ALARM); servers also by Redfish poll (>90, dwell 2).
        expects=(Expect("cpu_temp_critical", "CRITICAL", "alarm",
                        within_s=REDFISH_S if redfish else TRAP_S),),
        # >85 opens cpu_temp_high, folded under the critical
        allowed=("cpu_temp_high",),
        clear=Clear("undo", within_s=REDFISH_S + 60),  # temperatureNormal < 85
        ack=ack,
    )


def _psu_fail(dt: str, n: int) -> FaultCase:
    gap = None
    if dt != SERVER:
        gap = ("Network gear: the collector reads no PSU state over SNMP or gNMI "
               "and traps.yaml has no PSU trap; the sim sends none either. "
               "A dead supply on a switch is invisible.")
    return FaultCase(
        id=f"{SHORT[dt]}-PSU-{n:02d}", title=f"PSU Failure on a {dt}", device_type=dt,
        inject=Inject("fault", "psu_fail"),
        # servers: Redfish psu_state false -> psu_failure, ALERT (0147) MINOR
        expects=(Expect("psu_failure", "MINOR", "alert", within_s=REDFISH_S),),
        clear=Clear("undo", within_s=REDFISH_S),
        known_gap=gap,
        needs_redundant_power=True,
    )


def _trap(dt: str, code: str, n: int, trap: str, alarm_type: str, severity: str,
          cls: str, clear: Clear, title: str, gap: str | None = None,
          marks: tuple[str, ...] = (), ack: bool = False) -> FaultCase:
    return FaultCase(
        id=f"{SHORT[dt]}-{code}-{n:02d}", title=f"{title} on a {dt}", device_type=dt,
        inject=Inject("trap", trap),
        expects=(Expect(alarm_type, severity, cls),),  # type: ignore[arg-type]
        clear=clear, known_gap=gap, marks=marks, ack=ack,
    )


def _thermal_paste_expect(dev: dict) -> tuple[Expect, ...]:
    """Paste adds up to 25 K to the CPU die (capped at 95 C)."""
    base = dev.get("cpu_temp")
    if base is None:
        return ()
    peak = min(95.0, float(base) + 25.0)
    if peak > 92:     # margin over the 90 C limit
        return (Expect("cpu_temp_critical", "CRITICAL", "alarm", within_s=WEAR_S),)
    if peak > 87:     # margin over the 85 C limit
        return (Expect("cpu_temp_high", "MINOR", "alert", within_s=WEAR_S),)
    return ()


def _inlet_bias_expect(dev: dict) -> tuple[Expect, ...]:
    base = dev.get("inlet_temp")
    if base is None:
        return (Expect("inlet_temp_critical", "CRITICAL", "alarm", within_s=REDFISH_S),)
    reading = float(base) + 15.0
    if reading > 33:
        return (Expect("inlet_temp_critical", "CRITICAL", "alarm", within_s=REDFISH_S),)
    if reading > 28:
        return (Expect("inlet_temp_high", "MINOR", "alert", within_s=REDFISH_S),)
    return ()


# ------------------------------------------------------------------ servers

SERVER_CASES: tuple[FaultCase, ...] = (
    _cpu_high(SERVER, 1),
    _cpu_sustained(SERVER, 2),
    _memory_high(SERVER, 1),
    _temp_high(SERVER, 1, ack=True),
    _psu_fail(SERVER, 1),
    FaultCase(
        id="SRV-WEAR-01", title="Dried thermal paste on a server", device_type=SERVER,
        inject=Inject("degradation", "thermal_paste",
                      {"rate_per_h": 3600.0, "target": 25.0}),
        expects=(), expects_for=_thermal_paste_expect,
        allowed=("cpu_temp_high",),
        clear=Clear("undo", within_s=WEAR_S),
        observe_s=WEAR_S, marks=("slow",),
    ),
    FaultCase(
        id="SRV-WEAR-02", title="Worn fan on a server (fan 1 runs 80 % fast)",
        device_type=SERVER,
        inject=Inject("degradation", "fan_wear", {"rate_per_h": 3600.0, "target": 0.8}),
        # Platform design: no rule on fan speed; the SV-2 detector is advisory
        # and off. Required: no false alarm. Raising nothing is the design.
        expects=(), clear=Clear("undo", within_s=60), observe_s=300,
    ),
    FaultCase(
        id="SRV-SNS-01", title="Inlet sensor reads 15 K high on a server",
        device_type=SERVER,
        inject=Inject("sensor", "inlet_temp", {"bias": 15.0}),
        expects=(), expects_for=_inlet_bias_expect,
        allowed=("inlet_temp_high",),
        clear=Clear("undo", within_s=REDFISH_S + 60),
    ),
    FaultCase(
        id="SRV-SNS-02", title="CPU temperature sensor freezes on a server",
        device_type=SERVER,
        inject=Inject("sensor", "cpu_temp", {"stuck": True}),
        # A frozen value inside the band is not an alarm condition.
        expects=(), clear=Clear("undo", within_s=60), observe_s=300,
    ),
    FaultCase(
        id="SRV-LNK-01", title="Server uplink cable broken", device_type=SERVER,
        inject=Inject("link", "production", peer_type="switch"),
        # LINK_DOWN from both ends -> link_down MAJOR ALARM; the later end is
        # folded under the earlier one, so ONE panel row names both ends.
        expects=(Expect("link_down", "MAJOR", "alarm"),),
        clear=Clear("undo", within_s=180),      # linkUp trap
        ack=True,
    ),
    _trap(SERVER, "TRP", 1, "COLD_START", "device_restarted", "INFO", "alert",
          Clear("hand"), "Cold start"),
    _trap(SERVER, "TRP", 2, "AUTH_FAILURE", "auth_failure", "MINOR", "alert",
          Clear("hand"), "Authentication failure"),
    _trap(SERVER, "TRP", 3, "COLD_START", "device_restarted", "INFO", "alert",
          Clear("age", within_s=AGE_RESTART_S), "Cold start ages out", marks=("slow",)),
)

# ------------------------------------------------------------------ network


def _network_cases() -> tuple[FaultCase, ...]:
    out: list[FaultCase] = []
    for dt in NETWORK_TYPES:
        out.append(_cpu_high(dt, 1))
        if dt != "oob_switch":                       # sim has no Memory High there
            out.append(_memory_high(dt, 1))
        out.append(_temp_high(dt, 1))
        out.append(_psu_fail(dt, 1))
        out.append(_trap(dt, "TRP", 1, "AUTH_FAILURE", "auth_failure", "MINOR",
                         "alert", Clear("hand"), "Authentication failure"))
        out.append(_trap(dt, "TRP", 2, "COLD_START", "device_restarted", "INFO",
                         "alert", Clear("hand"), "Cold start"))
    out.append(_cpu_sustained("switch", 2))

    for dt in ("router", "firewall"):
        out.append(_trap(dt, "BGP", 1, "BGP_DOWN", "bgp_session_down", "CRITICAL",
                         "alarm", Clear("trap", trap="BGP_UP"), "BGP session down",
                         ack=dt == "router"))
    out.append(_trap("switch", "FLP", 1, "LINK_FLAP", "link_flap", "CRITICAL",
                     "alarm", Clear("hand"), "Link flap"))
    out.append(_trap("switch", "FLP", 2, "LINK_FLAP", "link_flap", "CRITICAL",
                     "alarm", Clear("age", within_s=AGE_TRAP_S), "Link flap ages out",
                     marks=("slow",)))

    for dt, peer in (("switch", "router"), ("firewall", "switch"), ("load_balancer", "switch")):
        out.append(FaultCase(
            id=f"{SHORT[dt]}-LNK-01", title=f"Cable broken between a {dt} and a {peer}",
            device_type=dt, inject=Inject("link", "production", peer_type=peer),
            expects=(Expect("link_down", "MAJOR", "alarm"),),
            clear=Clear("undo", within_s=180),
        ))

    for dt in ("switch", "router"):
        out.append(FaultCase(
            id=f"{SHORT[dt]}-WEAR-01", title=f"Receive errors climbing on a {dt}",
            device_type=dt,
            inject=Inject("degradation", "link_errors", {"rate_per_h": 36000.0, "target": 500.0}),
            expects=(Expect("if_errors_high", "MINOR", "alert", within_s=900),),
            clear=Clear("undo", within_s=300),
            known_gap=("No rule creates if_errors_high; SNMP error counters are not "
                       "polled and the NW-1 detector is advisory and off. 500 errors/s "
                       "on a data port raises nothing."),
            marks=("slow",),
        ))
    return tuple(out)


NETWORK_CASES: tuple[FaultCase, ...] = _network_cases()

ALL_CASES: tuple[FaultCase, ...] = SERVER_CASES + NETWORK_CASES


def _check_unique() -> None:
    seen: set[str] = set()
    for c in ALL_CASES:
        if c.id in seen:
            raise ValueError(f"duplicate case id {c.id}")
        seen.add(c.id)


_check_unique()
