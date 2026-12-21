# Market Data: Operations

For operators and support (FR-09). Run every command in `deployments-experiments`. Dashboards, sending alerts, and the machine itself are in the [general operations](../../docs/OPERATIONS.md).

- **Something is wrong:** [Where to look](#where-to-look) · [Alerts](#alerts) · [Reading the log](#reading-the-log) · [Searches](#searches) · [Events](#events)
- **Data:** [Backup and restore](#backup-and-restore) · [Restoring after a loss](#restoring-after-a-loss)
- **Versions:** [Releasing](#releasing)
- **Background:** [Responsibility and targets](#responsibility-and-targets) · [What is observed](#what-is-observed)

## Responsibility and targets

The targets are proposed in the [design](../../../market-data/docs/DESIGN.md#backup-recovery-and-operational-ownership), not agreed.

| | Target | Today |
| --- | --- | --- |
| Service owner, history owner, on call | Named before launch | Nobody |
| Availability for customers, over 30 days | 99.5% | Measured on one development machine only |
| Delivery of prices, 95% | Within 1 s | Measured; `PricesDeliveredLate` reports more |
| History lost at most | 5 minutes | Everything since the last `backup.sh`, less what the exchanges still have |
| Time to restore the history | 4 hours | A small copy restores in seconds. Not tried with a year of prices |
| Restore test | Every 3 months | By hand; `RestoreTestOverdue` reminds you |

If the service stops, customers see no prices. If only the database stops, live prices continue, and records wait on disk for about seven days.

## Where to look

| Question | Look at |
| --- | --- |
| Is everything all right, and since when not? | The [dashboard](http://127.0.0.1:3001/d/market-data), started with `sh scripts/monitoring.sh` |
| What are the operating system and all deployed software doing? | [Live system](http://127.0.0.1:3001/d/market-data-live), every 5 seconds |
| How do trades move, and what is stored where? | [Market Data](http://127.0.0.1:3001/d/market-data), "From exchange to customer and database" and "Storage" |
| Which operating system, and which software of which version is deployed? | [System information](http://127.0.0.1:3001/d/market-data-system) |
| Which version of this service runs, and who answers for it? | [Market Data](http://127.0.0.1:3001/d/market-data), "Deployments, backups and responsibility" |
| What is wrong now? | <http://127.0.0.1:9090/ops/status> |
| What happened, and why? | [Live system](http://127.0.0.1:3001/d/market-data-live), "Log" and below, or the log itself |
| How often, how fast, how much? | <http://127.0.0.1:9090/metrics>, where every measurement is explained |

## Reading the log

The service logs to standard output, so it appears in the terminal that runs `market-data/scripts/dev.sh`. It also writes JSON to one file a day and keeps 14 of them: in `../market-data/service/data/logs` for `market-data/scripts/dev.sh`, and in the volume `queue` for a container.

With the monitoring running, search the last 30 days in [Live system](http://127.0.0.1:3001/d/market-data-live). Every JSON line says which copy wrote it: `service.name`, `service.version`, `service.instance.id` and `deployment.environment.name`.

| Variable | Values | Default |
| --- | --- | --- |
| `LOG_DIR` | Folder for the daily files. If it cannot be written, the service warns and continues | Set by the scripts and the image |
| `DEPLOYMENT_ENVIRONMENT` | `local`, `staging` or `production`; shown in the log, dashboards and alerts. Set it in `market-data/.env` | `local` |
| `LOG_FORMAT` | `text` for people, `json` for tools | `text` |
| `RUST_LOG` | A level, or levels by part. `info,market_data::live=debug` adds one line per request | `info` |

Use `json` in production: it also keeps text received from an exchange from imitating a log line.

If nothing reads the log, prices continue. Up to 10,000 lines wait; further ones are dropped and counted in `log_lines_dropped_total`.

## Searches

At the top of "Live system", put the number, exchange or event in "Contains". The same from the files:

A customer reports a problem and quotes the `X-Request-Id` of the answer:

```bash
jq -c 'select(.span.request_id == "8392565326ba5a30")' ../market-data/service/data/logs/*.jsonl
```

What happened to an exchange:

```bash
jq -c 'select(.exchange == "binance")' ../market-data/service/data/logs/*.jsonl
```

One recording gap, from opening to repair. The number is also its `id` in the table `recording_gap`:

```bash
jq -c 'select(.gap == 42)' ../market-data/service/data/logs/*.jsonl
```

Only problems:

```bash
jq -c 'select(.level == "WARN" or .level == "ERROR")' ../market-data/service/data/logs/*.jsonl
```

## Events

Search by `event`; the wording of `message` may change. Fields ending in `_ms` are milliseconds.

| Event | Level | Meaning |
| --- | --- | --- |
| `service.started`, `service.stopping`, `service.stopped` | Info | With version, commit and process number, or the reason. `part_failed` means that a supervisor must restart it |
| `service.part_failed`, `http.server.failed` | Error | A part crashed; the service stops |
| `log.file_failed` | Warning | `LOG_DIR` cannot be written; the log goes to standard output only |
| `service.stop_incomplete` | Warning | Some connections did not close within 8 s |
| `recording.disabled`, `history.disabled` | Warning | No database address is configured |
| `database.migrated` | Info | The `migrate` command finished |
| `feed.connected`, `feed.connection.replaced` | Info | `connection` numbers the connections to this exchange since the start |
| `feed.disconnected`, `feed.connect_failed`, `feed.connection.replace_failed` | Warning | With the cause and the next attempt |
| `feed.trades_missed` | Warning | The exchange's numbering shows missing trades |
| `feed.rejected` | Warning | Something malformed or implausible. At most one line per exchange every 10 s; `suppressed` counts the rest |
| `feed.price_jump.held`, `feed.price_jump.settled` | Warning, info | A move over 10% waits for confirmation; then how many trades were accepted and rejected |
| `feed.audit.failed`, `feed.audit.recovered` | Warning, info | The exchange's REST service stopped or resumed answering. Live prices continue, but silent failures are harder to notice |
| `quotation.status.changed` | Info | One pair became current, stale or unavailable |
| `exchange.disruption.started`, `exchange.disruption.ended` | Warning, info | The same per exchange, with the duration. Also started by an ordinary stop, so ignore it after `service.stopping` |
| `recording.role.changed` | Info | This copy records, stands by or waits |
| `recording.gap.opened` | Warning | A period was not recorded |
| `recording.gap.progressed`, `recording.gap.split`, `recording.gap.repaired` | Info | `detail` says whether it was restored to the second or the minute |
| `recording.gap.repair_failed` | Warning | Will be tried again |
| `recording.gap.abandoned` | **Error** | The exchange no longer has the data: this history is lost |
| `recording.repair.failed`, `recording.repair.waiting` | Error, debug | A fault in the database; or only an outage, which `history.storing.failed` reports |
| `recording.queue.failed`, `recording.queue.recovered` | Error, info | The disk queue cannot be written, for example because it is full |
| `recording.queue.line_skipped` | Warning | Normal for one line after a crash |
| `recording.overloaded` | Error | Trades arrived faster than they could be recorded |
| `history.storing.failed`, `history.storing.recovered` | Warning, info | The database is unreachable; records wait on disk |
| `history.query.failed` | Warning | A customer's history request failed |
| `history.daily_check.passed`, `.differs`, `.postponed` | Info, warning, warning | Yesterday's history compared with the exchange's own |
| `http.accept.failed`, `http.accept.unbounded` | Warning | Usually too many open connections |
| `http.request.completed` | Debug | One answered request. For a stream, the time until it started |

Ordinary requests, trades and database writes are counted in the metrics instead of logged, because there can be thousands a second.

The log never contains database passwords, customer addresses or numbers chosen by a client.

## Alerts

Every alert carries `owner: unassigned`. When someone is named, change it in `market-data/monitoring/alerts.yml` and in "About this service" on the dashboard.

| Alert | Fires when | First action |
| --- | --- | --- |
| `ServiceUnreachable` (critical) | The page or prices cannot be opened for 1 min | Restart, or roll back |
| `AvailabilityBudgetBurning` | Interruptions use up the proposed 0.5% too fast, over 1 h or 6 h | Compare them with starts and deployments on the dashboard |
| `ServiceRestartsOften` | 3 starts in 15 min | Read `service.part_failed` and the lines before each start, or roll back |
| `ServiceMemoryHigh` | Over 200 MiB for 10 min; the limit is 256 MiB | Check the viewers. If it keeps growing, restart and report a leak |
| `AllExchangesNotLive` (critical) | No live price from anywhere for 30 s | Check our own network |
| `ExchangeNotLive` | One exchange has no live price for 2 min | Check its status page and our network path |
| `PricesDeliveredLate` | 95% delivery time over 1 s for 5 min | Check viewers, processor and bandwidth |
| `ExchangeReconnectsOften` | Over 5 reconnects in 10 min | Read the causes in `feed.disconnected` |
| `SharedMarketDiffers` | Binance and Tokocrypto trades differ for 10 min | Product reviews the shared-market label |
| `RecordingDelayed` | Nothing stored for 5 min | Check the database and disk queue |
| `GapNotRepaired` | A gap is open for 1 h | Check the exchange's history API and `recording.gap.repair_failed` |
| `DatabaseDown` | No answer for 1 min | Start it; prices wait in the disk queue |
| `BackupOverdue` | No backup for 26 h, or never | Run `sh market-data/scripts/backup.sh` and read its error |
| `RestoreTestOverdue` | No proven restore for 92 days, or never | Run `sh market-data/scripts/backup.sh restore-test` |

If `ServiceUnreachable` fires but prices still arrive, open <http://127.0.0.1:8080>. "Not found" with `dev.sh` means that the built page is gone; run `sh market-data/scripts/dev.sh` again, which builds it.

To restart the service, use `docker compose --profile app restart service` for a container, or run `sh market-data/scripts/dev.sh` again. `docker compose start service` fails with "missing dependency migrate".

## Backup and restore

```bash
sh market-data/scripts/backup.sh
```

This saves the price history to `market-data/backups/` while the service keeps running. It keeps 35 days, and the first copy of each month for a year. Nothing runs it automatically yet, so `BackupOverdue` fires until it runs daily, for example from cron:

```text
15 2 * * * cd /path/to/deployments-experiments && sh market-data/scripts/backup.sh >> market-data/data/backup.log 2>&1
```

Prove that the newest copy works, after the first backup and then every three months. This restores it to an empty temporary database, and compares the rows of every table and all daily closing prices. The real database is not touched:

```bash
sh market-data/scripts/backup.sh restore-test
```

**This is not yet what production needs.** The design asks for at most 5 minutes of loss, encryption and another location. Today up to a day can be lost, or everything if this machine is lost. Choose the hosting first: a managed database covers all three. Until then, copy `market-data/backups/` somewhere safe.

### Restoring after a loss

The damaged database is kept under another name until you delete it.

1. Stop the service. Prices that arrive from now on are refilled from the exchanges, as far as they still have them. For a container, and for the measurements:

   ```bash
   docker compose --profile app --profile monitoring stop service postgres-exporter
   ```

2. Restore the copy next to the damaged one:

   ```bash
   docker compose exec -T postgres createdb -U market_admin market_restored
   ```

   ```bash
   docker compose exec -T postgres pg_restore --exit-on-error -U market_admin -d market_restored < market-data/backups/daily/market-<time>.dump
   ```

3. Exchange the two:

   ```bash
   docker compose exec -T postgres psql -U market_admin -d postgres -c "ALTER DATABASE market RENAME TO market_damaged" -c "ALTER DATABASE market_restored RENAME TO market"
   ```

   If it says that the database is being used, something from step 1 still runs.

4. Start again with `docker compose --profile app --profile monitoring restart service postgres-exporter`, or `sh market-data/scripts/dev.sh`.
5. On the dashboard, "Last stored" must fall below 5 minutes, and "Open gaps" must return to 0 as the missing period is refilled.

On a new machine, run `docker compose up -d --wait postgres` first. Its empty database takes the place of the damaged one.

## Releasing

Two workflows check changes. The one in `market-data` checks the code: format, lint, API contract, all tests and known vulnerabilities. The one here builds the image from that code and checks alert rules, monitoring settings, trial deployments with a broken version and a rollback (`market-data/scripts/deploy-test.sh`), and a backup with its restore.

To publish, start the workflow "Deployments" by hand and give a version. It publishes only code whose own checks passed, as `ghcr.io/<owner>/market-data:<version>`.

Nothing is deployed automatically, because there is no server yet. To run a version with the local database on any machine with both folders and Docker:

```bash
IMAGE=ghcr.io/<owner>/market-data:v0.1.0 sh market-data/scripts/deploy.sh
```

The summary of the GitHub run also gives the image's address with its digest, `...@sha256:...`. Use that to be certain of running exactly the image that was tested, because a tag can be moved.

| Step of `market-data/scripts/deploy.sh` | If it fails |
| --- | --- |
| Build or download the image | Nothing has changed |
| Update the database schema | The running version continues |
| Replace the running copy, wait until it is ready, then check the page, the prices and the database connection | The version that was running is restored and the command reports an error. After a first deployment there is none: use `market-data/scripts/dev.sh` |

If a version is ready but behaves badly, return to the one before:

```bash
sh market-data/scripts/deploy.sh rollback
```

One earlier version is kept: the last different one that worked. Deploying the same version again, or one that fails, does not replace it.

Each attempt that reaches this script is one line in `market-data/data/deployments.jsonl`, with an `id`, the time, environment, commits and images. `ciRun` links to the GitHub run that tested a published image. The dashboard shows them too. `outcome` is `succeeded`, `returned` (the new version did not work and the one before runs again) or `failed` (stopped earlier, or there was nothing to return to; check what is running):

```bash
jq -r '[.time, .id, .environment, .action, .outcome, .fromRevision, .toRevision, .ciRun] | @tsv' market-data/data/deployments.jsonl
```

A rollback checks the page, the prices and the database connection too. If they do not work it reports an error and leaves the earlier version running, because there is none older to return to.

Rollback does not undo schema changes, so a migration may only add. Remove old columns in a later release.

To go back from the container to `market-data/scripts/dev.sh`, first run `docker compose --profile app stop service`.

Before using this on a server, replace the passwords in `market-data/compose.yaml`, which are for local use only, and put an HTTPS proxy in front of port 8080. Behind a proxy, set `trust_forwarded_for = true`; otherwise all customers count as one address and share its limit of 100 streams.

## What is observed

Checked against the DevOps skill's operational dashboard standard on 20 December 2026. **Verified** means seen with real data in a separate test environment on one machine; nothing has been verified in production. Nobody owns these signals yet.

| Subject | Status | Where, or why not |
| --- | --- | --- |
| Identity: purpose, environment, version, commit, instance, running time | Verified | Dashboard |
| Dependencies: exchanges, their REST services, database | Verified | Dashboard |
| Owner, history owner, on call | **Missing** | Nobody is named. Shown as "Not assigned" |
| Availability from outside, error budget | Verified | Dashboard. The 99.5% target is proposed, not agreed |
| Prices: delivery time, freshness, gaps, completeness | Verified | Dashboard |
| Requests: rate, failures, time to answer | Verified | Dashboard |
| Service: processor, memory, open files, restarts | Verified | Dashboard |
| Log search, following one request | Verified | Live system |
| Database: size, connections, transactions, locks, reads from memory | Verified | Dashboard |
| Slow database queries | Deferred | Needs the extension `pg_stat_statements`. The service's own lookup and write times show a problem first |
| Data process: received, refused, sent, waiting, stored, repaired | Verified on this Mac | Dashboard |
| Storage: tables, volumes, folders, growth | Verified on this Mac | Dashboard |
| Deployments: result, versions, CI run | Verified; CI link not yet | The link appears with the first image published by GitHub |
| Backup age, size, proven restore | Verified | Dashboard |
| Test reports | Linked | "CI and releases"; locally in `../market-data/qa/report` |
| Security events | Not applicable yet | There are no accounts to sign in to. CI checks known vulnerabilities |
| Cache, message queue, replication | Not applicable | There are none. The disk queue is on the dashboard |
| Traces across services | Not applicable | There is one service. The request number connects its log lines |
| Cost | Not available | Nothing is hosted yet |
| Delivery metrics (DORA) | Not available | They need production deployments and incident records. `market-data/data/deployments.jsonl` collects the first half |

The operating system, all deployed software, alert sending and the monitoring itself are in the [general coverage](../../docs/OPERATIONS.md#what-is-observed).
