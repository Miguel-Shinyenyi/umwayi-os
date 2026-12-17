# Modal options

## Purpose

This page lists what the Modal code sets today for each scaling option, what Modal offers beyond that, and what to build when. It changes no code: `deploy/` is untouched by this item. The facts come from [modal_projects.py](../deploy/modal_projects.py), [modal_app.py](../deploy/modal_app.py), [container.py](../deploy/container.py) and [modal-deploy.md](modal-deploy.md). Anything not in those files is marked `to check`.

## Current state

### What the code sets today

| Option | Value today | Where |
| --- | --- | --- |
| timeout, project slice | 19800 seconds (5.5 hours: 18000 slice plus 1800 margin) | [modal_projects.py](../deploy/modal_projects.py) lines 36 and 37, set at line 73 |
| timeout, probe | 600 seconds | [modal_projects.py](../deploy/modal_projects.py) line 83 |
| timeout, stop flag | 300 seconds | [modal_projects.py](../deploy/modal_projects.py) line 93 |
| timeout, terminal session | 14400 seconds (4 hours) | [modal_projects.py](../deploy/modal_projects.py) line 109 |
| timeout, test suite | 1800 seconds (30 minutes) | [modal_app.py](../deploy/modal_app.py) lines 24 and 50 |
| retries | not set anywhere | - |
| scaledown and idle | not set anywhere | - |
| min containers | not set anywhere | - |
| concurrency limit | not set anywhere | - |
| cpu, project slice | 2.0 | [modal_projects.py](../deploy/modal_projects.py) line 73 |
| memory, project slice | 4096 MiB | [modal_projects.py](../deploy/modal_projects.py) line 73 |
| cpu and memory, probe | 1.0 and 1024 MiB | [modal_projects.py](../deploy/modal_projects.py) line 83 |
| cpu and memory, terminal session | 1.0 and 2048 MiB | [modal_projects.py](../deploy/modal_projects.py) lines 109 and 110 |
| cpu and memory, test suite | 1.0 and 2048 MiB | [modal_app.py](../deploy/modal_app.py) line 50 |
| secrets | four names, never read by the code: umwayi-github, umwayi-ntfy, umwayi-blocklist, umwayi-cli-signin (G-0304 PR 4: no API key, no umwayi-helper) | [modal_projects.py](../deploy/modal_projects.py) lines 38, 53, 73, 109 and 110 |
| volumes | one per project, made on demand; the probe borrows the first project volume; the flag and shell functions mount every project volume | [modal_projects.py](../deploy/modal_projects.py) lines 51, 73, 83, 93, 109 and 110 |
| schedule | one Cron per enabled project, taken from the projects file; the test app has none and is started by hand | [modal_projects.py](../deploy/modal_projects.py) line 70, [modal_app.py](../deploy/modal_app.py) |
| Volume reload | every 60 seconds while a slice runs, plus a snapshot every 30 minutes; no reload before the first restore | [container.py](../deploy/container.py) lines 37, 38, 271 to 280 |

### What Modal offers beyond this

Only what the repository supports or is certain is listed; the exact spelling of each setting is `to check` against the installed Modal version at the first real run, because no real run on Modal happened yet.

| Option | What it does | Status |
| --- | --- | --- |
| retries with backoff for a failed slice | reruns the function when it fails, waiting longer between tries | Modal documents a retries setting for functions; the backoff shape is `to check` |
| keeping a container warm | keeps N containers idle so the next run starts at once | Modal documents a minimum containers setting; the price of an idle hour here is `to check` |
| a longer timeout | lets one run last longer than 19800 seconds | Modal documents a higher ceiling; the ceiling number is `to check` |
| concurrency limit | caps how many containers of one function run at once | Modal documents a maximum containers setting; the exact name is `to check` |
| a Volume reload before read | makes the newest committed Volume state visible before a read | already the Modal API the code calls (`reload`), see the table above |

### Recommendation per option

| Option | Verdict | Reason in one line |
| --- | --- | --- |
| retries with backoff for a failed slice | later | the driver already restarts the loop inside a slice, so a Modal retry would rerun a whole slice and spend twice for the same work |
| keeping a container warm | skip | slices run every 6 hours or less often and last 5 hours, so a warm idle container would bill for hours of nothing |
| a longer timeout | skip | 5.5 hours already exceeds the 5 hour slice by design, and a longer bound would weaken the cap on Modal spend |
| concurrency limit | later | one function per project plus the lease already keeps slices apart, so a cap only matters if the lease ever lets two through |
| a Volume reload before read | later | the 60 second reload covers a running slice, and whether the first restore ever reads stale state is unproven until slices run for real |

## Decisions log

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-17 | This page records the options without changing `deploy/` (Opt-11) | the owner asked for an audit first and code later, after a real run |
| 2026-12-17 | Every recommendation waits for the first real run on Modal | [modal-deploy.md](modal-deploy.md) says no real run happened yet, so no tuning is proven |

## Open questions

- What are the exact Modal spellings and ceilings (retries shape, idle price, timeout ceiling, limit name) at the installed version when the first real run happens.
- Does the first restore of a slice ever read stale Volume state, which would promote the reload before read from later to now.
- Does the lease ever let two slice containers through, which would promote the concurrency limit from later to now.
