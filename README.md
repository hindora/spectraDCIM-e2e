# spectraDCIM-e2e

End-to-end alarm tests for spectraDCIM. Each case injects a fault in the simulator (spectraSIM), then checks that the platform raises the right alarm. It checks the alarm through the REST API and in the UI: the Home page, the alarm panel and the alarm detail. It then clears the fault and checks that the alarm clears too.

- Test cases for every device type and model: [docs/test-cases.md](docs/test-cases.md)
- CI: [docs/ci.md](docs/ci.md), the Jenkins pipeline
- Strategy: [docs/test-strategy.md](docs/test-strategy.md)
- Plan, with every case, its expected behaviour and the known gaps: [docs/test-plan.md](docs/test-plan.md)

## Layout

```
e2e/
  catalog.py      every fault case: inject, expect, clear  (the plan, executable)
  scenario.py     one case end to end: inject -> sim oracle -> API oracle -> UI oracle -> clear
  picker.py       chooses a quiet device, matches simulator <-> platform by name
  clients/        simulator and platform REST clients
  pages/          Playwright page objects: Home, alarm panel, alarm detail
  ledger.py       undo record of every live injection (crash-safe cleanup)
  config.py       .env.<target> settings
tests/
  test_smoke.py           read-only reachability, never injects
  test_server_faults.py   test_network_faults.py   test_trap_events.py
  test_framework.py       offline unit tests of the harness
tools/cleanup.py          undo what an interrupted run left behind
```

## Setup

```bash
python -m venv .venv && .venv/Scripts/activate     # Windows; source .venv/bin/activate elsewhere
pip install -e .
playwright install chromium
cp .env.example .env.faber    # fill in URLs and passwords
```

## Run

```bash
pytest -m unit                                   # offline
pytest -m smoke --target faber                   # no injection
pytest --target faber --allow-inject -m "server and not slow"
pytest --target faber --allow-inject -k SRV-TMP-01 --headed
python tools/cleanup.py --target faber           # after a crash or Ctrl+C
```

## Safety rules

- **Nothing injects without `--allow-inject`.** A target other than `faber` also needs `E2E_ALLOW_DEMO=1`.
- **Every injection is recorded before it is made and undone in teardown.** A run refuses to start while undo records from an earlier run are still pending.
- **Devices are picked quiet:** ONLINE with no open alarms. A PSU failure is injected only on a device with two power cords; on a single-supply device it would take the device dark.
- **Cases run one at a time,** so every alarm can be traced to its fault.

## Adding a fault

Add a `FaultCase` to `e2e/catalog.py`, giving the injection, the expected alarms (type, severity, class, deadline) and how it clears. Add its row to `docs/test-plan.md` §4. The parametrised tests pick it up.
