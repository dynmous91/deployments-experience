# market-data: Deployment

Everything needed to run, deploy, measure, save and restore [the service](../../market-data/README.md), which shows live BTC and USDT prices and records their history. Run every command in the folder above, `deployments-experiments`.

## Use

| Command | Purpose |
| --- | --- |
| `sh market-data/scripts/dev.sh` | Starts the database, then builds and runs the code, and the page if needed. Needs Rust and Node 22.12 |
| `sh market-data/scripts/stop.sh` | Stops a running copy |
| `sh market-data/scripts/deploy.sh` | Runs the production image instead; returns to the version before if the new one does not work |
| `sh market-data/scripts/deploy.sh rollback` | Returns to the version before |
| `sh market-data/scripts/backup.sh` | Saves the price history |
| `sh market-data/scripts/backup.sh restore-test` | Proves that the newest copy can be restored |

[Operations](docs/OPERATIONS.md) explains the log, every alert, releasing, and restoring after a loss.

## Files

| File | Purpose |
| --- | --- |
| `compose.yaml` | Containers `postgres`, `migrate`, `service`, `postgres-exporter`, with their ports, limits and volumes |
| `docker/Dockerfile` | Production image: the service and its page |
| `docker/Dockerfile.dockerignore` | Keeps everything but the code out of the image |
| `.env.example` | Settings; copied to `.env` on first use |
| `db/local-accounts.sql` | Accounts of a new local database |
| `db/monitoring-account.sql` | The account that measures the database; cannot read prices |
| `db/fingerprint.sql` | Describes the content of the database, to prove that a restored copy is complete |
| `scripts/` | The commands above |
| `scripts/deploy-test.sh` | Proves that deploying and returning work |
| `scripts/prepare-monitoring.sh` | Prepares folders and the database account; the monitoring runs it at every start |
| `scripts/common.sh` | Read by the others: where the code is |
| `monitoring/dashboards/market-data.json` | The [dashboard](http://127.0.0.1:3001/d/market-data) |
| `monitoring/playlists/market-data.json` | Its playlist |
| `monitoring/alerts.yml`, `alerts.test.yml` | 14 alerts and the availability measurements, with tests |
| `monitoring/targets.yml` | What is measured: service, page and prices from outside, database |
| `monitoring/logs.alloy` | Which log files are collected |
| `docs/OPERATIONS.md` | Runbook |
| `data/deployments.jsonl` | One line for each deployment or return; appears with the first `deploy.sh` |
| `data/metrics/` | Time and size of the last backup and restore test |
| `backups/` | Saved copies: daily for 35 days, monthly for a year |

`.env`, `data/` and `backups/` are not for Git.

## Settings

All have working defaults. Give them before a command, such as `IMAGE=... sh market-data/scripts/deploy.sh`, or where the table says.

| Setting | Meaning | Default | Set it in |
| --- | --- | --- | --- |
| `APP_DIR` | Folder with the code of the service, relative to where you run the command | `../market-data` beside this repository | The command |
| `IMAGE` | An image that was already built, for `deploy.sh` | Built from the code | The command |
| `DEPLOYMENT_ENVIRONMENT` | `local`, `staging` or `production`; shown in the log, dashboards and alerts | `local` | `.env` |
| `MIGRATION_DATABASE_URL`, `RECORDER_DATABASE_URL`, `HISTORY_DATABASE_URL` | Databases and accounts that `dev.sh` uses. A container has its own in `compose.yaml` | The local database | `.env` |
| `DATABASE_URL` | Database server for the tests of the code | The local database | `.env` |

Those of the log are in [Operations](docs/OPERATIONS.md#reading-the-log), and those of the service itself in `service/config/default.toml` of its code.

## What runs

| Part | Address on this machine | Keeps its data in |
| --- | --- | --- |
| Page, prices, history | <http://127.0.0.1:8080> | |
| Health, status, metrics, API reference | <http://127.0.0.1:9090/docs>; never expose it publicly | |
| Database `market`, PostgreSQL 18 | `127.0.0.1:55432` | Volume `market-data_history` |
| Disk queue and log, as a container | | Volume `market-data_queue` |
| Disk queue and log, with `dev.sh` | | `../../market-data/service/data` |

| Database account | Used by |
| --- | --- |
| `market_admin` | Schema changes, backups, tests |
| `recorder` | Recording prices |
| `history` | History lookups, read-only |
| `monitoring` | Measurements; cannot read prices |

| Image | Meaning |
| --- | --- |
| `market-data:local` | Built here by `deploy.sh` |
| `market-data:previous` | The version to return to |
| `market-data:replaced` | What ran when the last deployment began |

## What is elsewhere

| Subject | Where |
| --- | --- |
| Code, database schema (`service/migrations`), service settings (`service/config/default.toml`), tests | `../../market-data` |
| Checks of the code on GitHub | `../../market-data/.github/workflows/ci.yml` |
| Building, checking and publishing the image on GitHub | `../.github/workflows/ci.yml` |
| Grafana, Prometheus, log storage, alert sending, measurement of the machine | `../compose.yaml` and `../monitoring` |

## Not done yet

The [limits](../README.md#limits) of all deployments have the complete list. For this project:

- Backups are made only when you run the command, and are kept only on this machine.
- Nobody is named as owner or on call, and alerts are not sent to anyone.
- There is no server, so every password here is for local use only.
