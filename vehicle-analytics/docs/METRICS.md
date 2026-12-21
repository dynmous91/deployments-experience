# Vehicle analytics: what to measure, and why

This page sets out which numbers show whether vehicle analytics does its job, which show whether a deployment went well, and how the dashboard presents both. It starts from the service's own requirements and design ([REQUIREMENTS.md](../../../vehicle-analytics/REQUIREMENTS.md), [DESIGN.md](../../../vehicle-analytics/docs/DESIGN.md#observability)) and the measured load test ([TEST-REPORT.md](../../../vehicle-analytics/docs/TEST-REPORT.md)). It uses no general checklist.

[OPERATIONS.md](OPERATIONS.md) has the alerts and what to do; [the dashboard](http://127.0.0.1:3001/d/vehicle-analytics) shows the numbers.

## What the service must achieve

Vehicle analytics turns a stream of vehicle rows (every second) and a daily file into trips, driving behaviour, warnings and service reminders for owners. It also writes two result files a day for the client's platform. Five promises follow from that, and each needs its own measurement:

| Promise | Why it matters | Failure looks like |
| --- | --- | --- |
| Owners can open their page | It is the product | Page down, slow, or errors |
| Accepted data is never lost | The platform deletes what we confirm | A confirmed row missing from a trip |
| Trips are right and on time | The main thing owners look at | Wrong distance, or a trip that appears 15 min late |
| Warnings are believable | False alarms frighten owners; missed ones are dangerous | A jump in warnings after a release |
| The client gets its files daily | The existing platform depends on them | No result files for yesterday |

A healthy server process says little about these. The service can be "up" while the worker falls 15 minutes behind, and the load test showed exactly that.

## Software metrics

Grouped by the question an operator asks. **Target** comes from DESIGN.md; **measured** is the load test of 20 to 21 December 2026 on one Mac (10,000 simulated vehicles). Metric names are those on `:8102/metrics` (server) and `:8103/metrics` (worker).

### 1. Can owners use it? (user-facing, black box and RED)

| Measure | Metric | Target | Measured | Why this one |
| --- | --- | --- | --- | --- |
| Page reachable from outside | `probe_success{job="vehicle-owner-view"}` | 99.5% over 30 days (proposed) | Not yet measured over time | The only check that sees what an owner sees, including a broken page build |
| Owner API duration, 95% | `vehicle_http_request_duration_seconds{surface="owners"}` | 0.3 s at 50 req/s | 35 ms (585 ms on a busy machine) | Requirement AC-24. Shown per route, because one slow query hides in an average |
| Request rate by route | `vehicle_http_requests_total` | 50 req/s design; 11 req/s estimated busiest | | Gives the denominator for errors; shows which views owners use |
| Failed requests (5xx) | same, `status="5xx"` | Under 2% for 10 min | 0 | Separates our failures from refusals (4xx), which are normal: another owner's vehicle answers 404 by design |

### 2. Is data arriving, and can it be trusted? (input pipeline)

| Measure | Metric | Target | Measured | Why |
| --- | --- | --- | --- | --- |
| Rows per second by source | `log_rows_total{source}` | 1,500/s design | 1,500/s; 6,000/s within latency | Traffic. A drop to zero is the earliest sign that the platform stopped |
| Freshness of the stream | `log_last_saved_timestamp_seconds{source="stream"}` | Data within 5 min in the daytime | | "No data" is the most likely real incident, and a silent one |
| Batch answer time, 95% | `log_batch_seconds` | 0.5 s | 24 ms quiet, 170 ms loaded, 1.27 s at twice the design | The platform waits for our answer before it sends more |
| Refused rows by reason | `log_rows_refused_total{code}` | Under 1% | | A changed log format shows up here first, before owners notice |
| Batches without needed columns | `log_format_changes_total` | 0 | | The whole batch is refused, so the format change must be found at once |
| Busy answers | `log_batches_delayed_total` | Rare | | Saturation of the input: more than 8 batches at once |
| Rows only in the daily file | `log_rows_only_in_file_total` vs `log_rows_total{source="stream"}` | Under 1% a day (proposed) | 1,613 lost on purpose, all recovered | Shows whether the stream loses data, and how much the daily file repairs |

### 3. Are trips right and on time? (the worker, saturation)

| Measure | Metric | Target | Measured | Why |
| --- | --- | --- | --- | --- |
| **Trip visible after its end, 95%** | `trip_publication_delay_seconds` (new) | **2 min** | **910 s; only 62% on time** | **The one target the load test failed.** Before this change nothing measured it in production |
| Vehicles waiting, oldest wait | `work_waiting`, `work_oldest_seconds` | Oldest under 5 min | | The queue behind the delay above. It rises before the delay does |
| One vehicle's calculation, 95% | `recalculation_seconds` | About 1 s in the delay budget | | Shows whether the queue grows because each item is slow or because there are too many |
| Vehicles set aside | `work_set_aside` | 0 | | After 5 failures a vehicle gets no trips at all until someone acts |
| Trips that disagree with the odometer | `trips_differ_from_odometer_total` | 0 without a gap | 646 of 646 trips right | Correctness. A rule change that breaks distances shows up here |
| Worker job turns, failures, last success | `worker_job_seconds`, `worker_failures_total`, `worker_job_last_success_timestamp_seconds` (new) | Every job finishes regularly | | A job that hangs silently (results, erasure) is otherwise noticed only by its missing output |

### 4. Does the client get its files? (outputs)

| Measure | Metric | Target | Why |
| --- | --- | --- | --- |
| Newest complete daily file | `daily_files_newest_complete_day` | Yesterday's complete by 02:00 | Without it the results rely on the stream alone |
| Daily files not complete | `daily_files_not_complete` | 0 | A cut-off file must be asked for again |
| Newest result files | `result_files_newest_day` | Yesterday's by 06:00 | The client's platform reads them |
| Day files per reading | `day_files_bytes / day_files_rows` | Under 12 bytes (8.1 measured) | Storage and backup cost; a new noisy signal raises it |

### 5. Are warnings believable? (business plausibility)

| Measure | Metric | Target | Why |
| --- | --- | --- | --- |
| New warnings per day by kind | `health_conditions_total{kind}` | Under 3 times the normal of the 6 days before | A rule or platform change that makes warnings jump must be caught before owners worry |
| Histories deleted by owners | `histories_deleted_total` (new) | | Privacy activity; also a sign of distrust |

### 6. Resources (USE)

| Measure | Source | Budget | Measured |
| --- | --- | --- | --- |
| Memory of each container against its limit | `host_container_memory_bytes` / `host_container_memory_limit_bytes` | 1 GB for all parts with 1,000 vehicles | 37 MB server and worker, 492 MB database at 10,000 vehicles |
| Processor of each container | `host_container_cpu_cores` | | |
| Database connections | `vehicle_database_connections`, `pg_stat_database_numbackends` | 12 server + 8 worker | |
| Database reachable | `vehicle_database_up` (new, every 10 s), `pg_up` | 1 | |
| Database size | `pg_database_size_bytes` | | |

### Signals deliberately not used

- **Vehicle numbers, request IDs or user IDs as metric labels.** They would create one series per vehicle. They are in the log, which is searchable.
- **CPU as an alert.** The worker can be idle while trips are late (waiting on the database) and busy while all is well. The delay and the queue are what matter.
- **Averages of response time.** The 95th percentile and the share within target are shown instead; an average hides the slow 5%.
- **"Uptime" of the process.** A process that is up but cannot reach its database answers `ready` falsely; readiness asks the database.

## Deployment metrics

A deployment has its own questions: did it work, how often do we change, how often does a change hurt, and how fast do we recover. The deployment record (`vehicle-analytics/data/deployments.jsonl`) holds the answers, and `deploy.sh` turns it into metrics for Prometheus after every attempt.

### Gates before a version counts as deployed

`deploy.sh` checks what a user and the platform need, not that the container started:

| Gate | Checks | If it fails |
| --- | --- | --- |
| Build | The image builds from the code, with its revision as a label | Nothing changes |
| Schema | `vehicle-analytics init` and the catalog load succeed against the database | The running version stays; nothing was stopped |
| Page | `GET /` returns the page | Returns to the version before |
| Owner API | `GET /v1/demo/owners` answers | Returns |
| Input | `POST /ingest/v1/batches` without a token answers 401, so the port and its checks work | Returns |
| Database | Both programs report `vehicle_database_up 1` | Returns |

### Delivery measurements (DORA)

| Measure | How it is measured here | Shown in |
| --- | --- | --- |
| Deployment frequency | Successful deployments in 30 days: `deployments_total{outcome="succeeded"}` | Dashboard "Deployments, 30 days" |
| Change fail rate | Attempts that failed or returned, out of all: `deployments_total{outcome=~"failed\|returned"}` | "Failed deployments" |
| Deployment time | `deployment_duration_seconds`: build, schema, start and gates | "Deployment took" |
| Failed deployment recovery time | Time from a failed attempt to the next success, from the record (`time` of each line) | "Deployment record" log panel. Not yet a single number: there is too little history |
| Change lead time | Commit to deployment | **Not measurable**: the code folder has no git history yet. The revision is a hash of the code until it does |

These describe one local machine. They become meaningful with a CI pipeline and a production environment, which do not exist yet.

### What to watch right after a deployment

The dashboard marks every start (blue) and every deployment (purple) on all graphs. In the first 15 minutes, compare with the time before the marker:

1. Owner page reachable and owner API 95% under 0.3 s.
2. Batch answer time and refused rows unchanged. A new refusal reason after a release is a bug in our reading, not the platform's.
3. Vehicles waiting and the oldest wait fall back after the restart. The worker restarts its jobs from the database, so a short rise is expected.
4. No `worker.failed` or `service.failed` in the log.
5. New warnings per hour unchanged. A jump means a rule changed meaning.

If 1, 2 or 4 fails: `sh vehicle-analytics/scripts/deploy.sh rollback`. Schema changes only add, so the version before works with the new schema.

## Dashboard layout

One dashboard, [Vehicle Analytics](http://127.0.0.1:3001/d/vehicle-analytics), read from top to bottom in the order an operator asks:

| Section | Answers | Main panels |
| --- | --- | --- |
| Now | Is anything wrong at this moment? | Owner page, server, worker, last stream row, trips on time, oldest wait, alerts, error budget, running version |
| From vehicle to owner | Does data become trips, warnings and files? | Numbered steps 1 to 6 in the order data moves, trust in the data, use by owners |
| Owner page and input | Rate, errors, duration (RED) | Requests, API 95% per route, batch answer time, failures, refusals, in progress |
| Worker | Is it keeping up? | Waiting, oldest wait, calculation time, job durations, work done, failures, last finished turn of each job |
| Files and storage | Did the client and we get our files? | Daily file, result files, bytes per reading, sizes, stream losses, connections |
| Resources | Is anything near its limit? (USE) | Processor, memory against limit, database work |
| Deployments, backups and recovery | What changed, and can we recover? | Deployments, change fail rate, last deployment, backup and restore age, deployment record |
| Log of every step | What exactly happened? | Warnings and errors by event, steps a minute, the log with search, errors |

Every panel has a description, opened with its "i": what it measures, the unit, the target and the alert that belongs to it. Targets appear as dashed lines. "No data" is shown as such, never as 0: a stopped worker must not look like an idle one.

## Logging

Every step writes one JSON line (`event` names the step), so the log answers what the metrics cannot: which vehicle, which batch, which file, and why. [OPERATIONS.md](OPERATIONS.md#log-events) lists every event.

- **Who wrote it:** every line has `spans[0]` with `role` (server or worker), `version`, `revision` and `environment`.
- **Which request:** lines inside a request have `spans[1].request_id`, also returned to the caller in `x-request-id`. A caller may send its own, short and plain.
- **Which job turn:** worker lines have `spans[1].job` and `turn`.
- **Volume:** per-request and per-batch lines are INFO. Per-vehicle calculation lines are DEBUG, because at design load there can be hundreds a second; their job writes an INFO summary each turn, and progress every 30 s while busy. `LOG_LEVEL=debug` shows them.
- **Privacy:** no VIN, user ID, name or token is written. Vehicles appear by their internal number, as before. Routes are logged as patterns (`/v1/vehicles/{id}/trips`), not addresses. The end-to-end test `operation.spec.ts` checks the logs for personal data.
- **Where:** standard error (as before), and with `LOG_DIR` also daily files `server.<day>.jsonl` and `worker.<day>.jsonl`, kept 14 days. Alloy sends them to Loki. If the disk is slow, lines are dropped rather than slowing the service.

## Open points

| Point | Consequence | Next step |
| --- | --- | --- |
| Trip delay failed the load test (910 s against 120 s) | The new metric and alert `VehicleTripsLate` will fire under real load | Investigate worker scheduling and queries with the new job metrics |
| No real traffic | Every number here comes from invented vehicles on one Mac | Load test on the planned server |
| No owner or on-call person | Alerts say `owner: unassigned` and reach only the dashboard | Name an owner; set a webhook ([shared runbook](../../docs/OPERATIONS.md#alerts)) |
| Availability objective proposed, not agreed | The error budget panel uses 99.5% | Agree it with the client |
| No traces | One request is followed through its log lines by `request_id` | Enough for one server and one worker; add OpenTelemetry if the service is split |
| Lead time not measurable | No git history in the code folder | Put the code under version control |
