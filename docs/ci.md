# CI with Jenkins

The [Jenkinsfile](../Jenkinsfile) runs this suite on a Windows Jenkins agent.

## What runs when

| Trigger | Unit | Smoke (read-only) | Fault injection |
|---|---|---|---|
| New commit on `main` (polled every 5 min) | yes | yes | no |
| Weekdays, between 10:00 and 11:00 | yes | yes | no |
| **Build with Parameters** | yes | yes | only with `ALLOW_INJECT` |

Fault injection also needs the smoke stage to pass, and is refused for any target but `faber`.

## Parameters

| Name | Meaning |
|---|---|
| `TARGET` | `faber` or `demo` |
| `ALLOW_INJECT` | inject live faults |
| `SUITE` | `server`, `network` or `all` fault cases |
| `INCLUDE_SLOW` | also the 5-30 minute cases |
| `KEYWORD` | pytest `-k` filter, e.g. `SRV-TMP-01` |
| `API_ONLY` | skip the browser checks |

## Results

- **Green:** everything that ran passed.
- **Yellow (unstable):** tests failed. See *Test Result* on the build.
- **Red:** the run itself broke, or cleanup failed.

An **Allure Report** link on the build page (and on the job page, with trends across builds) shows every test with its steps, timings and failure.

Playwright traces, screenshots, videos and `timings.jsonl` are under *Build Artifacts*. Traces hold a platform login token, so do not share them outside the team.

## Agent setup

- Windows, with Java 21, Git and Python 3.11 or later (`py` on PATH).
- Plugins: Pipeline, Git, JUnit, Timestamper, Credentials Binding, Plain Credentials, Allure.
- Tool: under *Manage Jenkins > Tools > Allure Commandline*, an installation named `allure` (Allure 2.x).
- A **Secret file** credential with ID `dcim-e2e-env-faber`: your filled `.env.faber`. For `demo`, add `dcim-e2e-env-demo`. Update the credential when a URL or password changes.
- A **Pipeline** job, *Pipeline script from SCM*, this repository, branch `main`, script path `Jenkinsfile`.

## Faults left behind

Each build runs `tools/cleanup.py` after fault tests, also when it fails or is aborted. If Jenkins or the machine stops mid-run, the undo record stays in `<JENKINS_HOME>/e2e-state/` and the next injection run refuses to start. From the job's workspace, with `.env.<target>` copied in:

```bat
set E2E_LEDGER=<JENKINS_HOME>\e2e-state\ledger.faber.json
.venv\Scripts\python tools\cleanup.py --target faber
```
