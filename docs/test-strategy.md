# Alarm behaviour end-to-end: test strategy

## Goal

Prove that a fault raised in the simulator reaches an operator correctly
through the whole chain. The chain has four stages:

```
simulator fault ─► device protocol (SNMP trap / poll, Redfish) ─► collector ─► ingest + alarm engine ─► alarm row ─► UI
                                                                                                    ├─ Home strip and site table
                                                                                                    └─ Alarm panel (Live / History)
```

For every fault the simulator can raise, the test checks four things:

1. The right alarm appears: type, severity, alarm or alert class, and on the right device.
2. It appears in time: within a set deadline from the moment of injection.
3. The UI shows exactly what the API says: the panel row, the detail modal and the Home counters.
4. It clears after the fault is removed: the alarm leaves Live and shows as Cleared in History.

## Scope

| In | Out (for now) |
|---|---|
| Server, switch, router, firewall, load balancer and OOB switch faults (phase 1) | Power, cooling, sensors and life safety. Phase 2 uses the same framework, adding catalogue entries. |
| One-click faults, wear, sensor faults on servers, cable breaks, one-off traps | Utility loss and other site-wide events: they set off hundreds of alarms. |
| Alarm panel, alarm detail modal, Home strip and site table | Incident page, e-mail and ticket integrations |
| ACK flow (one representative case per family) | Shelving, maintenance windows, rule editing |

## Approach

**Black box, through public interfaces only.**
- Faults are injected through the simulator's REST API, the same calls its own menu makes.
- Platform behaviour is read from its REST API (`/api/v1/alarms`, `/sites/overview`).
- What an operator sees is read from the browser with Playwright.
- No database access and no internal imports, so the suite runs against any deployment: Faber, or the GCP demo.

**Three oracles for each case, all required to pass:**

| Layer | Oracle | Why |
|---|---|---|
| Simulator | `GET /devices/{id}/faults` lists the fault as active | Shows that the injection happened. A missing alarm is then the platform's fault, not the test's. |
| Platform API | A new alarm row on the device with the expected `alarm_type`, `severity`, `response_class` and `state` | The source of truth. Exact, and fast to poll. |
| UI | The panel row, the detail modal and the Home counters match the API | This is what the operator actually sees. |

**Data-driven.** Each fault is one entry in `e2e/catalog.py`: what to inject, what to expect, and how it clears. A generic scenario runner turns every entry into one test, so adding a fault means adding one entry.

**Expectations come from the design, not from observation.** The values are traced from the platform's rule seeds, its trap mapping and the class table (`alarm_class`, migration 0147). Rules can be edited at runtime, so a changed rule shows up as a failing test. That is intended.

**Known gaps are tests too.** Where the platform has no path to an alarm (for example a PSU failure on network gear), the test asserts the behaviour an operator needs and is marked `xfail` with the reason.
- Fixing the gap turns the result into XPASS, which tells you to remove the marker.
- The gap list lives in [test-plan.md](test-plan.md) §5.

## Environments and safety

| Rule | How the suite enforces it |
|---|---|
| Fault injection is a live change to a shared estate | Every injecting test is skipped unless `--allow-inject` is given. Smoke tests never inject. |
| Run on Faber first; GCP (`demo`) only with permission | Pick the target with `--target faber\|demo`. `demo` needs `--allow-inject` and `E2E_ALLOW_DEMO=1`. |
| Nothing is left faulted | Each injection is written to a local ledger before the call. Teardown undoes it, even when the test fails. `python tools/cleanup.py` undoes whatever a crashed run left. |
| Do not disturb what is already alarming | The device picker chooses a device that is ONLINE with no open alarms. Sites can be excluded (`E2E_EXCLUDE_SITES`), for example a site whose chillers are failed on purpose. |
| One fault at a time | Tests run serially (no xdist), so each alarm can be traced to its own fault. |

## Timing model

Deadlines are per case, taken from the detection path. They are multiplied by `E2E_TIMEOUT_SCALE` for a slow host.

| Path | Typical | Default deadline |
|---|---|---|
| SNMP trap (CPU, memory, temperature, link, BGP, auth, restart) | Seconds | 90 s |
| Redfish poll (server temperature, PSU) | Interval 60 s, dwell of 2 samples | 240 s |
| Sustained CPU (`cpu_saturated`) | 300 s above 90 % | 480 s |
| Network poll rules (600 s interval) | 20 min or more | Not relied on: the trap path is tested |
| UI after the API | WebSocket refetch in 1.5–5 s, poll every 30 s | 45 s |
| Aged-out clears (auth failure, link flap, restart) | 900–1800 s | Marked `slow`. Otherwise cleared by hand in teardown. |

Each case records its measured raise and clear latency in `reports/timings.jsonl`, so regressions in speed are visible as well as regressions in behaviour.

## Pass criteria

A case passes when all of these hold:
- The simulator shows the fault active.
- Exactly the expected alarm types open on the device, with the right severity, class and state, within the deadline.
- The panel shows one row for the cause, with the device name, the condition, the severity chip and the class pill. Folded symptoms get no row of their own.
- The detail modal agrees with the row.
- The Home counters equal the API totals at that moment.
- After the clear, the alarm is CLEARED within the clear deadline, its row has left Live, and it appears in History.

## Reporting

- pytest results, with Playwright trace, screenshot and video kept on failure.
- `reports/timings.jsonl` holds one line per case: id, device, raise latency and clear latency.
- An `xfail` names its gap; an XPASS means a gap was closed.
