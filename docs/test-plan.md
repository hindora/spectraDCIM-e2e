# Alarm behaviour end-to-end: test plan, phase 1 (servers and network devices)

Strategy: [test-strategy.md](test-strategy.md). The executable form of this plan is `e2e/catalog.py`. The IDs here are the pytest IDs, so `pytest -k SRV-TMP-01` runs one case.

## 1. Test items

| Item | Version under test |
|---|---|
| Simulator (spectraSIM) | As deployed on the target. Fault API in `api/routers/devices.py`, `faults.py`, `topology.py`, `traps.py`. |
| Platform (spectraDCIM) | As deployed on the target. Alarm engine, trap mapping, class table (migration 0147). |
| UI | Home (`/`) and its alarm panel, and the alarm detail modal |

## 2. Environment and entry criteria

1. The target is reachable. The smoke tests pass: `pytest -m smoke --target faber`.
2. The platform is not "Monitoring blind". If it is, every fault case skips, because an alarm cannot be judged when telemetry is stale.
3. The ledger is empty. If it isn't, the run refuses to start until `tools/cleanup.py` is run.
4. Permission: a fault-injecting run needs `--allow-inject`. Faber comes first. The GCP demo also needs `E2E_ALLOW_DEMO=1` and the owner's yes.

## 3. Procedure, the same for every case

| Step | Action | Check (fails the case if not met) |
|---|---|---|
| 1 Pick | Choose a device of the case's type. It must be ONLINE with 0 open alarms, outside excluded sites, in service in the simulator, with no active simulator fault. | PSU cases: at least 2 power cords. Link cases: an unbroken cable to a peer of the named type. No suitable device skips the case. |
| 2 Baseline | Record the device's open alarm ids (and the peer's, for a link). | – |
| 3 Inject | Write the undo record to the ledger, then call the simulator. | – |
| 4 Simulator oracle | – | The fault is listed active (or the link is broken, or the trap is in the trap log) within 15 s. |
| 5 Raise | Poll `GET /api/v1/alarms?device_id=…&include_symptoms=true` every 5 s. | Each expected `alarm_type` opens within its deadline. `severity`, `response_class` and `state=ACTIVE` match. A folded alarm carries `is_symptom` or `root_cause_alarm_id`. |
| 6 No extras | – | No other new alarm types on the device, beyond the case's allowed list. |
| 7 Panel | Open `/?room=<room>` and search for the device name. | Exactly one Live row for each `own_row` alarm and none for folded ones. The row text is `<device>: <Condition>`, and the severity chip and the ALARM/ALERT pill match the API. |
| 8 Detail | Click the row. | The modal is labelled `<Condition> on <device>`, with the same severity and class, and reads "Unacknowledged". |
| 9 Home | Open `/`. | The Alarms counter equals `/sites/overview` `totals.rows_alarms`. For an alarm-class fault, the site's ALM tile is lit (`.on`). |
| 10 Ack (cases marked ACK) | Acknowledge in the modal, with a note. | The API shows ACKNOWLEDGED within 30 s. |
| 11 Clear | Do the case's clear: undo the fault, send the clearing trap, clear by hand, or wait for the age-out. | – |
| 12 Cleared | – | Every raised alarm is CLEARED within the clear deadline. It has left the Live tab and is in History with status "Cleared". |
| 13 Teardown (always) | Undo the injection if it is still on. One-off trap alarms are cleared by hand. The latency line goes to `reports/timings.jsonl`. | A failed undo stays in the ledger and is reported. |

Negative cases (no expectation) replace steps 5–10 with: no new alarm on the device for the observe window.

## 4. Cases

Notation used in the tables:
- **Sev / Class** is the stored severity and response class.
- An alert is capped at MINOR and an alarm floored at MAJOR (`alert_taxonomy.py:435-451`). The class comes from the class table in migration 0147.
- **Raise** and **Clear** are default deadlines in seconds, before `E2E_TIMEOUT_SCALE`.

### 4.1 Server (`tests/test_server_faults.py`, trap events in §4.3)

| ID | Fault (simulator) | Expected alarm | Sev / Class | Raise | Clear by | Clear | Notes |
|---|---|---|---|---|---|---|---|
| SRV-CPU-01 | CPU High: `cpu_usage` ramps to 93 % | `cpu_high` | MINOR / alert | 90 | Undo → cpuNormal trap (<70 %) | 180 | Comes from the trap: no server poll rule is enabled (`server-cpu-saturated` is seeded disabled). |
| SRV-CPU-02 *slow* | CPU High held over 300 s | `cpu_saturated`; `cpu_high` folded under it | CRITICAL / alarm; MINOR / alert | 480 | Undo | 240 | The simulator's HighCPUSustained trap. One panel row. |
| SRV-MEM-01 | Memory High: ramps to 88 % | `memory_high` | MINOR / alert | 90 | Undo → memoryNormal (<70 %) | 240 | The poll rule (>90 %) is never crossed, so the trap is the only path. |
| SRV-TMP-01 **ACK** | Temperature High: `cpu_temp` ramps to 93 °C | `cpu_temp_critical` (`cpu_temp_high` allowed, folded) | CRITICAL / alarm | 240 | Undo → temperatureNormal (<85) and Redfish 2×<85 | 300 | Trap and Redfish poll. Also tests the acknowledge flow. |
| SRV-PSU-01 | PSU Failure: PSU1 dead, PSU2 carries the load | `psu_failure` | MINOR / alert | 240 | Undo (replace PSU) | 240 | Redfish `psu_state=false`. No SNMP trap exists. Needs 2 cords, or the server goes dark. |
| SRV-WEAR-01 *slow* | Thermal paste: CPU +25 K (die capped at 95 °C) | Depends on baseline: peak >92 → `cpu_temp_critical`; >87 → `cpu_temp_high`; otherwise none | as named | 900 | Undo with restore | 900 | Die time constant 150 s. Expectation computed at run time from the device's own `cpu_temp`. |
| SRV-WEAR-02 | Fan wear: fan 1 runs 80 % above duty | **None** (watched 300 s) | – | – | Undo | – | By design: there is no fan-speed rule and the SV-2 detector is advisory and off. Checks for no false alarm. |
| SRV-SNS-01 | Inlet sensor reads +15 K | Baseline+15 >33 → `inlet_temp_critical`; >28 → `inlet_temp_high` | CRITICAL / alarm or MINOR / alert | 240 | Delete the fault | 300 | The sensor lies and the machine is fine. The platform cannot tell, which is correct, because it trusts the sensor. |
| SRV-SNS-02 | CPU temperature sensor frozen | **None** (watched 300 s) | – | – | Delete the fault | – | A frozen value inside the band is not an alarm. |
| SRV-LNK-01 **ACK** | Server ↔ switch production cable broken | `link_down`. One row naming both ends; the later end is folded. | MAJOR / alarm | 90 | Restore → linkUp | 180 | LINK_DOWN from both ends (`link_correlation.py`). |

### 4.2 Network devices (`tests/test_network_faults.py`)

Each of switch (SW), router (RT), firewall (FW), load balancer (LB) and OOB switch (OOB) runs the rows below that apply to it.

| ID pattern | Fault | Expected alarm | Sev / Class | Raise | Clear | Applies to | Notes |
|---|---|---|---|---|---|---|---|
| xx-CPU-01 | CPU High → 93 % | `cpu_high` | MINOR / alert | 90 | Undo, 180 | all five | Comes from the trap. The poll rule (>80 %, 3 samples at 600 s) would take about 20 min and is not relied on. |
| SW-CPU-02 *slow* | CPU High held over 300 s | `cpu_saturated` + folded `cpu_high` | CRITICAL / alarm | 480 | Undo, 240 | switch | |
| xx-MEM-01 | Memory High → 88 % | `memory_high` | MINOR / alert | 90 | Undo, 240 | not OOB (the simulator offers none) | |
| xx-TMP-01 | Temperature High → 93 °C | `cpu_temp_critical` | CRITICAL / alarm | 90 | Undo, 300 | all five | temperatureAlert trap, cleared by temperatureNormal. |
| xx-PSU-01 **GAP** | PSU Failure | `psu_failure` (needed) | MINOR / alert | 240 | Undo, 240 | all five | **xfail.** See gap G1. Needs 2 cords: a single-supply switch would go dark and take everything behind it down. |
| SW/RT-WEAR-01 *slow* **GAP** | Receive errors climb to 500/s on a data port | `if_errors_high` (needed) | MINOR / alert | 900 | Undo, 300 | switch, router | **xfail.** See gap G2. |
| SW-LNK-01 | Switch ↔ router cable broken | `link_down` | MAJOR / alarm | 90 | Restore, 180 | switch | |
| FW-LNK-01 | Firewall ↔ switch cable broken | `link_down` | MAJOR / alarm | 90 | Restore, 180 | firewall | |
| LB-LNK-01 | Load balancer ↔ switch cable broken | `link_down` | MAJOR / alarm | 90 | Restore, 180 | load balancer | |

### 4.3 One-off trap events (`tests/test_trap_events.py`)

| ID | Trap sent | Expected alarm | Sev / Class | Raise | Clear | Applies to |
|---|---|---|---|---|---|---|
| SRV-TRP-01, xx-TRP-02 | COLD_START | `device_restarted` | INFO / alert | 90 | By hand (the API's Clear) | server, all network |
| SRV-TRP-03 *slow* | COLD_START | `device_restarted` | INFO / alert | 90 | Ages out within 900 s (deadline 1080) | server |
| SRV-TRP-02, xx-TRP-01 | AUTH_FAILURE | `auth_failure` | MINOR / alert (sent as MAJOR, capped) | 90 | By hand | server, all network |
| RT-BGP-01 **ACK**, FW-BGP-01 | BGP_DOWN | `bgp_session_down` | CRITICAL / alarm | 90 | BGP_UP trap, 180 | router, firewall |
| SW-FLP-01 | LINK_FLAP | `link_flap` | CRITICAL / alarm | 90 | By hand | switch |
| SW-FLP-02 *slow* | LINK_FLAP | `link_flap` | CRITICAL / alarm | 90 | Ages out within 1800 s (deadline 1980) | switch |

The simulator offers no "Link Flap cleared" event, so a flap ends only when it ages out or an operator clears it.

## 5. Known gaps (each one is an xfail test, or untestable as noted)

| # | Gap | Evidence | Test |
|---|---|---|---|
| G1 | A PSU failure on network gear raises nothing. The collector reads no PSU state over SNMP or gNMI, `traps.yaml` has no PSU trap, and the simulator sends none. | platform `contracts/mappings/gnmi/paths.yaml:94-97`; sim `trap_rules.py` (no PSU rule) | xx-PSU-01 for 5 types |
| G2 | Interface errors raise nothing. No rule creates `if_errors_high`, SNMP error counters are not polled, and the NW-1 detector is advisory and off. | `alert_taxonomy.py:527`, `standard.yaml:70-88`, migration 0127 | SW-WEAR-01, RT-WEAR-01 |
| G3 | A link down on an OOB switch raises no alarm: `oob_switch` is missing from the linkDown/linkUp device types. | `traps.yaml:2837-2852`; collector `mapping/traps.go:222-245` | **Untestable through the simulator.** Its link break works on the production layer only (400 otherwise). Kept here, not in code. |
| G4 | The simulator never sends a PSU trap, and its server BMC SNMP data hard-codes PSU status OK. | sim `snmprec_generator.py:780-783` | Covered by SRV-PSU-01 passing on Redfish alone. A simulator item, not a platform one. |
| G5 | There is no ISA-18.2 "returned to normal, unacknowledged" state: a clear goes straight to CLEARED. | platform migration 0005 | Not asserted. Record it if ISA-18.2 conformance is wanted. |
| G6 | A one-off auth failure or cold start stays open up to 30 or 15 minutes, with nothing that clears it. | `reconcile.py:194-239` | Covered by the age-out cases. |

## 6. Exit criteria

A run is green when all of these hold:
- Every non-gap case passes or is skipped for a stated reason (no candidate device, or monitoring blind).
- Every gap case is XFAIL. An XPASS means a gap closed: remove its marker.
- The ledger is empty at the end.
- No timing is more than 2× the median of the last three runs (`reports/timings.jsonl`).

## 7. Run book

```bash
pip install -e . && playwright install chromium
cp .env.example .env.faber            # fill in passwords

pytest -m unit                                                  # harness only, offline
pytest -m smoke --target faber                                  # reach and read, no injection
pytest --target faber --allow-inject -m "server and not slow"   # quick server pass, about 25 min
pytest --target faber --allow-inject -m "network and not slow"
pytest --target faber --allow-inject -k SRV-TMP-01 --headed     # watch one case
pytest --target faber --allow-inject --api-only -m "not slow"   # no browser
python tools/cleanup.py --target faber                          # after a crash
```

Run time (not measured yet): fast cases take about 3–6 min each, mostly waiting for the clear. All non-slow cases together are roughly 3–4 h. The slow set adds about 2 h.

## 8. Phase 2 (same framework, catalogue entries only)

Power (UPS, PDU, generator, ATS, switchgear), cooling (chiller, CRAH, CDU, pump, tower, valve), sensors and life safety, then site-wide events in an isolated window. Each family adds rows to §4 and entries to `e2e/catalog.py`.
