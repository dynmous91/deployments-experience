# Vehicle Analytics: Operations

How to deploy, watch, diagnose and recover vehicle analytics on this machine. Why each number is measured: [METRICS.md](METRICS.md). The service itself: [its README](../../../vehicle-analytics/README.md).

- [Responsibility and targets](#responsibility-and-targets) · [Where to look](#where-to-look) · [Reading the log](#reading-the-log) · [Log events](#log-events)
- [Alerts](#alerts) · [Common problems](#common-problems) · [Releasing](#releasing) · [Backup and restore](#backup-and-restore) · [What is observed](#what-is-observed)

## Responsibility and targets

| | |
| --- | --- |
| Environment | One machine, for development, with invented vehicles. No staging or production |
| Owner, on call | Nobody is named (`owner: unassigned`). Whoever runs the machine answers |
| Client-side owners | Platform team: the log and daily files. Vehicle engineers: health rules. See [DESIGN.md](../../../vehicle-analytics/docs/DESIGN.md#backup-recovery-and-operational-ownership) |
| Access | An account on this machine that may use Docker. Every port listens on 127.0.0.1 only |
| Sign-in | `DEMO_SIGN_IN=yes`: anyone on this machine may choose an owner. Never with real data |

| Target (from DESIGN.md) | Measured by | Alert |
| --- | --- | --- |
| Owner API 95% within 0.3 s | `vehicle_pages:p95_seconds:5m` | `VehiclePagesSlow` |
| Batch 95% within 0.5 s | `vehicle_input:p95_seconds:5m` | `VehicleInputSlow` |
| Trip visible 95% within 2 min | `vehicle_trips:published_in_time:ratio_30m` | `VehicleTripsLate` |
| Daily file results within 2 h | `daily_files_newest_complete_day`, `result_files_newest_day` | `VehicleDailyFileMissing`, `VehicleResultFilesMissing` |
| At most 24 h lost, restored within 1 h | Backup age, restore test | `VehicleBackupOverdue`, `VehicleRestoreTestOverdue` |
| Owner page available 99.5% over 30 days (proposed) | `vehicle_owner_view:available` | `VehicleOwnerPageDown` |

## Where to look

| Address | What |
| --- | --- |
| <http://127.0.0.1:8100> | The owner page |
| <http://127.0.0.1:3001/d/vehicle-analytics> | The dashboard: everything below, with the log |
| <http://127.0.0.1:8102/metrics>, <http://127.0.0.1:8103/metrics> | Server and worker metrics. `/health/ready` answers 503 without the database |
| <http://127.0.0.1:9091/alerts?search=Vehicle> | Every alert and its state |
| <http://127.0.0.1:9091/targets?search=vehicle> | Whether everything is measured: `vehicle-analytics`, `vehicle-owner-view`, `vehicle-database` |

The monitoring is shared with the other projects: start it with `sh scripts/monitoring.sh` in `deployments-experiments`. It measures whichever copy answers on ports 8100 to 8103, the containers or `../vehicle-analytics/scripts/dev.sh`.

## Reading the log

Every step of the server and the worker writes one JSON line: to standard error, and in the containers also to a file a day (`server.<day>.jsonl`, `worker.<day>.jsonl`, kept 14 days) on the volume `vehicle-data`. Alloy sends both to Loki, so the dashboard's "Log" panel searches 30 days.

Each line has:

| Field | Meaning |
| --- | --- |
| `timestamp`, `level` | UTC; `DEBUG`, `INFO`, `WARN` or `ERROR` |
| `event` | The step, such as `batch.saved`. Search by this; the wording of a message may change |
| `spans[0]` | Which program: `role` (server or worker), `version`, `revision`, `environment` |
| `spans[1]` | Inside a request: `request_id`, `surface`, `method`, `route`. Inside a worker job: `job`, `turn` |
| `duration_ms`, `duration_s`, `elapsed_s` | How long, with the unit in the name |
| `vehicle` | The internal number of a vehicle, never its VIN |

| Setting | Effect | Default |
| --- | --- | --- |
| `LOG_LEVEL` (or `RUST_LOG`) | `debug` adds one line per vehicle calculation, per received batch and per unchanged result day. Set `VEHICLE_LOG_LEVEL=debug` before `deploy.sh` | `info` |
| `LOG_DIR` | Folder for the daily files; set by the image | Unset outside the image |
| `DEPLOYMENT_ENVIRONMENT` | Shown in every line, dashboard and alert | `local` |

If the disk cannot keep up, file lines are dropped rather than slowing the service; standard error still has them.

### Searches

In the dashboard, put a word in "Search" and choose a role. The same from the files of the containers:

```bash
docker compose exec vehicle-server sh -c 'cat /app/data/logs/*.jsonl' | grep '"event":"batch.saved"' | tail -5
```

An owner or the platform quotes the `x-request-id` of an answer:

```bash
docker compose exec vehicle-server sh -c 'cat /app/data/logs/server.*.jsonl' | grep '"request_id":"18f2a3b4c5d-42"'
```

Everything one job turn did, for example a failing result run:

```bash
docker compose exec vehicle-worker sh -c 'cat /app/data/logs/worker.*.jsonl' | grep '"job":"results"' | grep -E 'ERROR|worker.failed'
```

One vehicle's calculations (with `LOG_LEVEL=debug`), by its internal number:

```bash
docker compose exec vehicle-worker sh -c 'cat /app/data/logs/worker.*.jsonl' | grep '"vehicle":7,'
```

In Grafana's Explore, with Loki: `{service_name="vehicle-analytics", role="server"} | json | event="batch.saved" | refused > 0`.

## Log events

| Event | Level | Program | Meaning |
| --- | --- | --- | --- |
| `service.starting` | Info | both | Settings that explain behaviour: time zone, age limits, data folder, user ID column. Never passwords, database addresses or the token |
| `database.connected`, `database.connect_failed` | Info, error | both | Each account's pool, with its size and the time it took |
| `server.started`, `worker.started` | Info | | Listening addresses, whether the page is served, demo sign-in |
| `server.demo_sign_in` | Warning | server | Anyone may choose an owner |
| `server.no_pages` | Warning | server | `WEB_DIR` is missing; only the API answers |
| `service.stopping`, `service.stopped` | Info | both | The signal, then the time it ran |
| `service.failed` | Error | both | The program stopped because of this error |
| `database.unavailable`, `database.available` | Error, info | both | The 10-second check lost or found the database again; once per change |
| `health.not_ready` | Warning | | `/health/ready` could not reach the database |
| `request.completed` | Info, warn (busy), error (5xx) | server | Every request: `status`, `duration_ms`, `outcome` (ok, refused, busy, failed). Its span has `request_id` and the route pattern |
| `request.failed` | Error | server | The reason for a 5xx answer to an owner |
| `batch.received` | Debug | server | Rows and bytes of a batch before it is checked |
| `batch.saved` | Info | server | `rows`, `new`, `not_kept` (consent off), `repeated`, `changed`, `refused` and `refused_reasons`, `duration_ms` |
| `batch.refused` | Info, warning (token) | server | The whole batch was refused, with its `code` |
| `batch.columns_missing` | Error | server | The log format changed; the columns are named |
| `batch.busy` | Warning | server | More than 8 batches at once; the platform sends again in 2 s |
| `batch.failed` | Error | server | Nothing was saved; the platform sends it again |
| `history.deletion_requested`, `service.recorded` | Info | server | An owner deleted their driving history, or recorded a service |
| `live.opened`, `live.closed` | Info | server | An owner page follows a vehicle live; when it stops: `reason` (closed, time, stopping, database), `events`, `rows`, `duration_s` |
| `live.busy`, `live.failed` | Warning | server | 64 live views are open already; or the database did not answer, and the page opens a new view |
| `simulation.started`, `simulation.stopped` | Info | server | Simulated drives asked for from the owner page: `vehicle` (none for all), `cars`, `minutes` |
| `simulation.unreachable`, `simulation.refused` | Warning | server | The simulator did not answer within 5 s, or refused; the page says so |
| `simulator.started`, `simulator.stopped` | Info | simulator | The simulator program, its input address and number of cars |
| `simulator.drive_started`, `simulator.drive_ended` | Info, error (failed) | simulator | One drive: `car` number, `minutes`, `behavior`; then `state` (finished, stopped, failed), `rows_sent`, `rows_refused`, `send_failures` |
| `simulator.send_failed`, `simulator.send_gave_up` | Warning, error | simulator | A row was not delivered and is sent again (`retry_in_s`), or given up after five tries |
| `simulator.row_refused`, `simulator.send_refused` | Warning, error | simulator | The input refused a row, or the whole request (token, format) |
| `worker.job_scheduled` | Info | worker | Each job and how often it runs |
| `worker.job_completed` | Info (debug if nothing to do) | worker | One turn: `items` done and `duration_ms` |
| `worker.job_progress` | Info | worker | Every 30 s while `recalculate` works through a backlog |
| `worker.failed` | Error | worker | A turn failed; it is tried again next turn |
| `recalculate.completed`, `recalculate.dropped`, `recalculate.repeated` | Debug | worker | One vehicle: readings, trips, incomplete trips; or why its result was not saved |
| `recalculate.failed` | Error | worker | One vehicle failed; `set_aside` after 5 attempts |
| `file.reading`, `file.progress`, `file.read` | Info | worker | A daily file: bytes, every 100,000 rows, then rows read, new, refused, absent and time |
| `file.already_read`, `file.put_away` | Info | worker | A file seen before; moved to `done/` or `refused/` |
| `file.not_complete` | Error | worker | Cut off, columns missing, or over 1% of the stream's rows absent |
| `results.written`, `results.unchanged`, `results.waiting`, `results.skipped` | Info, debug, debug, info | worker | Result files for a day, and why a day was not written yet |
| `day.moving`, `day.moved` | Info | worker | A finished day becomes a day file: rows and time |
| `day_file.removed`, `history.expired` | Info | worker | Removed because older than kept |
| `history.erased` | Info | worker | A deletion carried out: trips, readings, day files and days to write again |
| `housekeeping.completed` | Info | worker | The hourly job: days moved and files removed |

The log never contains VINs, user IDs, names, tokens or database passwords. `qa/e2e/operation.spec.ts` of the service checks this.

## Alerts

Every alert carries `owner: unassigned` and a link here. They reach the dashboard only, until a webhook is set ([shared runbook](../../docs/OPERATIONS.md#alerts)).

| Alert | Fires when | First action |
| --- | --- | --- |
| `VehicleOwnerPageDown` | The page or the owner list does not open from outside for 2 min | `docker compose --profile app ps`; read the server's last lines; roll back |
| `VehicleProgramDown` | The server or the worker does not answer on its operation port for 2 min | Search `service.failed`; `docker compose --profile app restart vehicle-server` (or `vehicle-worker`) |
| `VehicleDatabaseDown` | A program or postgres-exporter cannot reach the database for 1 min | Check `vehicle-postgres` and free disk. Input is not confirmed meanwhile, so nothing is lost |
| `VehicleRestartsOften` | A program started 3 times in 15 min | Search `service.failed`; roll back if it began with a deployment |
| `VehicleRequestsFailing` | Over 2% of requests answer 5xx for 10 min | Search `request.failed`; database first, then the last deployment |
| `VehicleInputSlow` | 95% of batches take over 0.5 s for 10 min | Compare rows a second with 1,500; check database work and connections |
| `VehiclePagesSlow` | 95% of owner requests take over 0.3 s for 10 min | Find the slow route on the dashboard; check the database |
| `VehicleNoData` | No stream row saved for 5 min, 06:00 to 22:00 Jakarta | Ask the platform team; check port 8101. In the demo it fires whenever no car drives: press **Jalankan semua mobil** on the owner page, or `uv run demo/cars.py drive` |
| `VehicleManyRefusals` | Over 1% of rows refused for 10 min | "Rows refused, by reason" on the dashboard; a new reason usually means a changed format |
| `VehicleFormatChanged` | A batch arrived without needed columns | Search `batch.columns_missing`; tell the platform team which columns |
| `VehicleStreamLosesRows` | Over 1% of a day's rows came only through the daily file | Check our refusals and `batch.busy` first, then ask the platform team |
| `VehicleDailyFileMissing` | Yesterday's daily file not complete by 02:00 | Ask the platform team for it. Results are written from the stream at 05:00 |
| `VehicleDailyFileIncomplete` | A daily file is cut off, lacks columns or misses over 1% of the stream's rows | Search `file.not_complete`; ask for the file again |
| `VehicleConditionsJump` | New warnings in a day are 3 times the normal of the 6 days before | Check the last rule release or platform change before owners are worried |
| `VehicleWorkDelayed` | A vehicle waits over 5 min for its trips, for 2 min | Search `worker.failed` and `worker.job_progress`; check database work |
| `VehicleTripsLate` | Under 95% of trips visible within 2 min, for 10 min | Compare vehicles waiting with calculation time. Known: the load test reached 62% |
| `VehicleSetAside` | A vehicle failed 5 times and gets no trips | Search `recalculate.failed` with its number; after the repair run `retry`, see [operator commands](#operator-commands) |
| `VehicleJobFailing` | A worker job failed 3 times in 10 min | Search `worker.failed` with that job |
| `VehicleJobStalled` | A job has not finished for 10 min (housekeeping: 3 h) | Search the job's last lines; restart the worker if it hangs. Unfinished work is done again |
| `VehicleOdometerDifference` | A trip's distance differs from the odometer without a gap | Stop releases of trip rules; examine the vehicle |
| `VehicleResultFilesMissing` | No result files for yesterday by 06:00 | Search `results` and `worker.failed` |
| `VehicleDayNotMoved` | No finished day became a day file for 5 days | Search `day.moving` without `day.moved`; check free disk |
| `VehicleFilesGrowing` | Day files take over 12 bytes a reading for 1 h Look for a new noisy signal with `signals`, see [operator commands](#operator-commands) |
| `VehicleBackupOverdue` | No backup for 26 h, or none at all | `sh vehicle-analytics/scripts/backup.sh` |
| `VehicleRestoreTestOverdue` | No restore test for 3 months, or none at all | `sh vehicle-analytics/scripts/backup.sh restore-test` |
| `VehicleDeploymentFailed` | A deployment or rollback failed in the last hour | Last line of `vehicle-analytics/data/deployments.jsonl`; the log of the new version |

An alert is over when it disappears from <http://127.0.0.1:9091/alerts>. Check there after every repair: a dashboard can look calm when nothing is measured.

## Common problems

| What you see | Likely cause | What to do |
| --- | --- | --- |
| `deploy.sh` stops at "Database and schema" | The database is not ready, or `init` failed | `docker compose logs --tail 30 vehicle-postgres`; the running version was not touched |
| `deploy.sh` returns to the version before | A gate failed; the last lines are printed | Fix and deploy again. The record says at which `step` |
| Ports 8100 to 8103 in use | `../vehicle-analytics/scripts/dev.sh` runs | `deploy.sh` stops it by itself; another program must be stopped by hand |
| The dashboard shows "No data" for trips | No trips ended since the start, or no data was sent | Send the demo cars (below); "No data" is not "0" |
| `vehicle-analytics` targets down in Prometheus | Nothing runs on 8102/8103 | Deploy, or start `dev.sh` |
| No new log lines | Alloy or Loki stopped | `docker compose --profile monitoring restart loki alloy`. The files keep 14 days |
| The Langsung panel says "Terputus" (disconnected) | The server restarted, or 64 live views are open | It connects again every 3 s by itself; look for `live.busy` or `live.failed` |
| The Simulasi part is missing from the Kendaraan tab | `SIMULATOR_URL` is not set, or `DEMO_SIGN_IN` is off | Both are in `compose.yaml`; deploy again |
| "Simulator sedang tidak bisa dihubungi" | `vehicle-simulator` is not running | `docker compose --profile app up -d --wait vehicle-simulator`; then `docker compose logs --tail 20 vehicle-simulator` |
| Simulated drives start but no rows arrive | The simulator cannot reach the input, or its token is wrong | Look for `simulator.send_failed` or `simulator.send_refused`; it retries for about 50 s per row |

Send the ten demo cars to the deployed copy (30 days, then daily files), from `../vehicle-analytics`:

```bash
INGEST_TOKEN=local-deployment-token-000000 uv run demo/cars.py send
```

Daily files go to the folder `incoming` of the data volume. `cars.py` writes them to `../vehicle-analytics/data/incoming`, which the containers do not see. Copy them in through the worker, so that they belong to its user (`docker compose cp` makes them another user's, and moving them to `done/` then fails with "Permission denied"):

```bash
for f in ../vehicle-analytics/data/incoming/vehiclestatus-*; do docker compose exec -T vehicle-worker sh -c "cat > /app/data/incoming/$(basename "$f")" < "$f"; done
```

The worker waits until a file has not changed for a while, then reads it: watch for `file.read` and `file.put_away` in the log.

### Operator commands

The program's commands for operators need the administrator's database address, which the running containers do not have:

```bash
docker compose exec -e ADMIN_DATABASE_URL=postgres://postgres:local-admin@vehicle-postgres:5432/vehicle_analytics vehicle-worker vehicle-analytics retry
```

Replace `retry` (calculate again for vehicles set aside) with `signals` (signals that never changed, per model) or `odometer-restart VIN TIME`.

## Releasing

```bash
sh vehicle-analytics/scripts/deploy.sh
```

1. Builds one image for both roles, labelled with the revision (the git commit; `local-<hash of the code>` while the code has no git).
2. Starts the database and runs `vehicle-analytics init` and the catalog load. If this fails, nothing else changes.
3. Stops a development copy on the same ports.
4. Starts server and worker, then checks the page, the owner list, the input's refusal of a missing token, and both programs' database connection.
5. Keeps the version before as `vehicle-analytics:previous`, or returns to it if a check fails.

Return to the version before by hand:

```bash
sh vehicle-analytics/scripts/deploy.sh rollback
```

Schema changes only add, so the version before works with the new schema. Every attempt is a line in `vehicle-analytics/data/deployments.jsonl` with its outcome, step, duration and revisions; the dashboard marks each one. [METRICS.md](METRICS.md#what-to-watch-right-after-a-deployment) says what to compare in the first 15 minutes.

## Backup and restore

```bash
sh vehicle-analytics/scripts/backup.sh
```

Saves the database (`pg_dump`, consistent with its fingerprint) and the day files to `vehicle-analytics/backups/daily/`, kept 14 days. Then prove that the newest copy can be restored:

```bash
sh vehicle-analytics/scripts/backup.sh restore-test
```

It restores into an empty temporary database and compares the row counts of every result table and a fingerprint of all trips.

Production needs more: run both daily by a scheduler, encrypt, and copy to another machine. Deleted histories must be applied again after a restore: the table `erasure` is in the backup, and the worker erases what is not yet erased.

### Restoring after a loss

1. `docker compose --profile app stop vehicle-server vehicle-worker`
2. Restore the database: `docker compose exec -T vehicle-postgres pg_restore --clean --if-exists -U postgres -d vehicle_analytics < vehicle-analytics/backups/daily/vehicle-<time>.dump`
3. Restore the day files: `docker compose run --rm --no-deps -v "$PWD/vehicle-analytics/backups/daily:/b:ro" --entrypoint sh vehicle-server -c 'cd /app/data && tar -xzf /b/vehicle-<time>.days.tar.gz'`
4. `sh vehicle-analytics/scripts/deploy.sh`. The platform resends the last 24 hours it holds.

## What is observed

| Subject | Status | Where |
| --- | --- | --- |
| Owner page from outside | Configured | "Now" and `VehicleOwnerPageDown` |
| Requests: rate, errors, duration per route | Configured | "Owner page and input" |
| Input: rows, refusals, batch time, busy, format | Configured | "From vehicle to owner", "Owner page and input" |
| Trips: delay after the end, queue, calculation time, correctness | Configured; the delay metric is new | "Worker" |
| Worker jobs: duration, work, failures, last success | Configured | "Worker" |
| Daily, day and result files | Configured | "Daily files, day files, result files and storage" |
| Database: reachability, size, connections, transactions | Configured | "Resources", "Files and storage" |
| Containers: processor, memory against limit | Configured, from the shared host measurement | "Resources" |
| Log of every step, searchable | Configured | "Log of every step" |
| Deployments, change fail rate, deployment time | Configured | "Deployments, backups and recovery" |
| Live views and the simulator: open views, rows pushed, drives, rows sent, retries, refusals | Configured; demo only, no alert | "Live view on the owner page, and the simulated cars" |
| Backup and restore age | Configured | Same |
| Change lead time | **Missing**: no git history in the code folder | |
| Traces across programs | **Not used**: one request stays in one program; `request_id` joins its lines | |
| Owners' experience in the browser (page load time) | **Missing** | |

"Configured" becomes "verified" in [the README](../README.md#checks) once seen working with real telemetry.
