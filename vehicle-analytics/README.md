# Vehicle analytics: deployment, monitoring and backup

Runs [vehicle analytics](../../vehicle-analytics/README.md) as containers on this machine, measures it with the shared monitoring, and saves its data. The code stays in `../../vehicle-analytics`; this folder knows only how it runs.

**Status (21 December 2026):** deployed locally with invented vehicles. See [Checks](#checks) for what has been seen working.

| Document | Answers |
| --- | --- |
| [docs/METRICS.md](docs/METRICS.md) | What should be measured in the software, in deployments and on the dashboard, and why |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | How to deploy, read the log, answer alerts, back up and restore |

## How it fits together

```mermaid
flowchart LR
  platform([Platform or demo/cars.py]) -->|8101 batches| server
  owner([Owner]) -->|8100 page, API, live stream| server
  subgraph project [vehicle-analytics]
    init[vehicle-init<br/>schema, catalog] --> db
    server[vehicle-server] --> db[(vehicle-postgres)]
    worker[vehicle-worker] --> db
    worker --> volume[/vehicle-data<br/>files, day files, logs/]
    server --> volume
    exporter[vehicle-postgres-exporter] --> db
    server -->|start, stop| simulator[vehicle-simulator<br/>demo cars]
    simulator -->|8101 batches| server
    deploy[deploy.sh] --> record[/deployments.jsonl<br/>deployments.prom/]
    backup[backup.sh] --> copies[/backups/, backup.prom/]
  end
  subgraph shared [Shared monitoring]
    prometheus[Prometheus] --> grafana[Grafana]
    loki[(Loki)] --> grafana
    alloy[Alloy] --> loki
    blackbox[blackbox]
    node[node-exporter]
  end
  prometheus -->|8102, 8103 metrics| server
  prometheus --> worker
  prometheus --> exporter
  prometheus -->|8104 metrics| simulator
  prometheus --> blackbox -->|opens the page| server
  prometheus --> node -->|reads| record
  node --> copies
  alloy -->|reads log files| volume
  alloy --> record
```

## Use

Needs Docker with Compose and Python 3. Run every command in `deployments-experiments`, with ports 8100 to 8104 and 55436 free.

| Command | Does |
| --- | --- |
| `sh vehicle-analytics/scripts/deploy.sh` | Builds the images, updates the schema, starts server and worker, checks them; returns to the version before if a check fails. Then starts the simulator |
| `sh vehicle-analytics/scripts/deploy.sh rollback` | Returns to the version before |
| `sh vehicle-analytics/scripts/backup.sh` | Saves the database and day files to `vehicle-analytics/backups/` |
| `sh vehicle-analytics/scripts/backup.sh restore-test` | Restores the newest copy to a temporary database and compares it |
| `sh scripts/monitoring.sh` | Starts the shared dashboards, logs and alerts, for every project |
| `docker compose --profile app stop vehicle-server vehicle-worker` | Stops the service; the data stays |

Then send the ten demo cars, from `../vehicle-analytics`:

```bash
INGEST_TOKEN=local-deployment-token-000000 uv run demo/cars.py send
```

| Address | What |
| --- | --- |
| <http://127.0.0.1:8100> | Owner page. Owners 5002, 5003, 5007 and 5107 are the interesting ones. The Kendaraan tab has the live panel and the simulation buttons |
| <http://127.0.0.1:3001/d/vehicle-analytics> | Dashboard |
| <http://127.0.0.1:9091/alerts?search=Vehicle> | Alerts |

### Simulate cars from the owner page

The Kendaraan tab has a panel called **Langsung** (live). The server pushes every new reading of the chosen vehicle to it as it is saved: speed, a five-minute speed chart, engine, odometer, range, acceleration, fuel use and the last rows.

Under it, **Simulasi** starts simulated drives:

| Button | Does |
| --- | --- |
| Jalankan mobil ini | The chosen car drives for the minutes chosen (2 to 30) |
| Hentikan mobil ini | Stops it; a last row with the engine off closes the trip |
| Jalankan semua mobil | All ten cars drive at once |
| Hentikan semua | Stops every drive |

The simulator (`vehicle-simulator`, `../vehicle-analytics/demo/simulator_service.py`) uses the same cars as `demo/cars.py`. It sends one row a second per car to the normal input, with the input token, exactly as a platform would. Each drive continues from the odometer the service last saw. If the server does not answer, it sends the same row again after 1, 2, 5, 10 and 30 s, so a deployment during a drive loses nothing. A trip appears about 2 minutes after the car stops.

The buttons exist only while `DEMO_SIGN_IN=yes` and `SIMULATOR_URL` are set. Without them the address answers "not found" and the page hides the panel's Simulasi part. Only the chosen owner's own current, simulated vehicle can be started one by one; a real vehicle never.

## Settings

In `compose.yaml`, all for this machine only:

| Setting | Value | Note |
| --- | --- | --- |
| `VEHICLE_APP_DIR` | `../../vehicle-analytics` | Where the code is |
| `VEHICLE_INGEST_TOKEN` | `local-deployment-token-000000` | The platform's token; a secret elsewhere |
| `VEHICLE_LOG_LEVEL` | `info` | `debug` adds one line per vehicle calculation, and per simulated row |
| `VEHICLE_SIMULATOR_TOKEN` | `local-simulator-token-0000000` | Between the server and the simulator; a secret elsewhere |
| `DEPLOYMENT_ENVIRONMENT` | `local` | Shown in every log line, metric and alert |
| `DEMO_SIGN_IN` | `yes` | Invented data only |
| `MAX_AGE_DAYS`, `KEEP_READINGS_DAYS` | 31, 38 | The design uses 7 and 14; the demo sends a month at once |
| Passwords | `local-*` in `compose.yaml` and `db/local-accounts.sql` | This repository is public; real ones belong in a secret store |

## Where things are

```text
compose.yaml                 database, init, server, worker, simulator, postgres-exporter
docker/Dockerfile            one image for both roles
docker/Dockerfile.simulator  the simulated cars, Python standard library only
db/local-accounts.sql        the two service accounts and the monitoring account
db/fingerprint.sql           what a restored copy must match
scripts/deploy.sh            deploy, check, roll back, record
scripts/backup.sh            save, and prove a restore
scripts/stop.sh              stops a development copy on the same ports
scripts/prepare-monitoring.sh run by ../scripts/monitoring.sh
scripts/make_dashboard.py    writes monitoring/dashboards/vehicle-analytics.json; edit this, not the JSON
monitoring/targets.yml       what Prometheus measures
monitoring/alerts.yml        alerts from the service's design, and their tests
monitoring/logs.alloy        which log files go to Loki
monitoring/dashboards/       the dashboard
docs/                        METRICS.md and OPERATIONS.md
data/                        deployment record and metrics for node-exporter; not for Git
backups/                     not for Git
```

## Checks

| What | Last seen working |
| --- | --- |
| `cargo test` of the service with the new logging | 21 December 2026, on a Mac |
| `promtool test rules` of every alert | 21 December 2026 |
| `cargo clippy -D warnings`, `cargo fmt --check`, `promtool check rules` (33 rules), `sh scripts/check.sh` | 21 December 2026 |
| Deployment with every check passing | 21 December 2026: first build 340 s, rebuild 1338 s on a busy machine (load about 18) |
| Rollback to the version before, then forward again without a build | 21 December 2026: 8 s and 15 s |
| Automatic return: a build whose page is missing was refused and the version before kept running | 21 December 2026: 48 s, recorded as `returned` |
| A build that cannot run stops at the schema step; nothing is replaced | 21 December 2026, recorded as `failed` at `migrate` |
| Trips of the deployed copy against the simulator's known answers | 21 December 2026: 638 trips, 0 differ |
| Backup and restore test | 21 December 2026: 19 MB, restored and equal in 60 s. The day-file part was empty: no day had been moved yet |
| Logs and metrics reach Loki and Prometheus; database notices no longer flood the log | 21 December 2026 |
| Live panel and simulation buttons on the owner page, in a browser | 21 December 2026: one car, then all ten; speed, engine and status followed within a second; 0 rows refused |
| Stopping a simulated drive closes its trip; another owner's vehicle answers "not found" | 21 December 2026 |
| Ten cars at once without "busy" answers from the input | 21 December 2026: 1,112 rows, 0 sent again (before spreading the cars over the second: 19 of 349) |
| A new release reaches an open browser (`Cache-Control: no-cache` on the page) | 21 December 2026 |
| Anything on a Linux server or in production | Never |
