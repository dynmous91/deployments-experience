# Deployments

Runs, deploys, measures and saves the experiments beside this folder, with one command for each task.

Each project has its own complete folder here; only what all projects share is at the top. The projects are [market-data](market-data/README.md), [vehicle-analytics](vehicle-analytics/README.md) and [ai-food-creative](ai-food-creative/README.md).

**Status:** everything runs on one machine, for development. There is no server, nobody is on call, and backups stay on the same machine. [Limits](#limits) lists what is missing before production.

- [What it is for](#what-it-is-for) · [How it fits together](#how-it-fits-together) · [Getting started](#getting-started) · [Commands](#commands)
- [Where things are](#where-things-are) · [Decisions](#decisions) · [Checks](#checks) · [Limits](#limits)

## What it is for

A service that works on a developer's machine still needs answers to other questions: which version runs, whether customers can open it, how to return to the version before, and whether its data can be restored. The code of a project should not have to carry those answers, and the next project should not have to invent them again.

| You want to | Use |
| --- | --- |
| Work on a service with a real database | `dev.sh` of that project |
| Try a version as it would run on a server, and return if it fails | `deploy.sh` of that project |
| See whether everything works, and find out why not | The dashboards, started by `scripts/monitoring.sh` |
| Keep the data, and prove that a copy can be restored | `backup.sh` of that project |
| Respond to an alert | The runbook: [shared](docs/OPERATIONS.md#alerts), [market-data](market-data/docs/OPERATIONS.md#alerts) or [vehicle-analytics](vehicle-analytics/docs/OPERATIONS.md#alerts) |

## How it fits together

```mermaid
flowchart LR
  customer([Customer]) --> service
  exchanges([Exchanges]) --> service
  subgraph project [market-data]
    service[Service] --> postgres[(PostgreSQL)]
    exporter[postgres-exporter] --> postgres
    backup[backup.sh] --> postgres
    service --> files[/Log files/]
    deploy[deploy.sh] --> record[/Deployment record/]
  end
  subgraph shared [Shared monitoring]
    prometheus[Prometheus] --> alertmanager[Alertmanager]
    alloy[Alloy] --> loki[(Loki)]
    grafana[Grafana] --> prometheus
    grafana --> loki
    blackbox[blackbox]
    node[node-exporter]
    host[host_metrics.py]
  end
  prometheus -->|measures| service
  prometheus -->|measures| exporter
  prometheus --> blackbox -->|opens pages| service
  prometheus --> node -->|reads results| backup
  prometheus --> host
  alloy -->|reads| files
  alloy -->|reads| record
  alertmanager -.->|if an address is set| oncall([On call])
```

The monitoring only reads. If it stops, the service does not notice. Every port is reachable from this machine only.

## Getting started

| Needed | For | Used here |
| --- | --- | --- |
| Docker with Compose | Everything | Docker 29.7, Compose 5.3 |
| Rust | `dev.sh` only; `deploy.sh` builds in a container | 1.89 in the image |
| Node 22.12 or newer | `dev.sh` only, to build the page when it is missing or older than its code | 22 in the image |
| Python 3 | "Live system", and the checks | 3.10 |
| `jq` | The checks, and searching logs | |
| Free ports | 8080, 9090, 55432, 3001, 9091, 9101 | |
| Memory | Up to 2 GiB for all monitoring containers together | |

1. Get both repositories. The folder names matter, because the two refer to each other, and this one is named differently on GitHub:

   ```bash
   git clone git@github.com:dynmous91/deployments-experience.git deployments-experiments && git clone -b developments git@github.com:dynmous91/coin-market-data.git market-data
   ```

2. Run every command in `deployments-experiments`:

   ```bash
   cd deployments-experiments
   ```

3. Start the service. The first run builds it and its page. It stays in this terminal until you press Ctrl+C:

   ```bash
   sh market-data/scripts/dev.sh
   ```

   Without Rust and Node, use `sh market-data/scripts/deploy.sh` instead. The page is at <http://127.0.0.1:8080>.

4. In a second terminal, start the monitoring. The first command is for "Live system", which stays empty without it:

   ```bash
   python3 -m pip install -r monitoring/host/requirements.txt
   ```

   ```bash
   sh scripts/monitoring.sh
   ```

It worked if every source on <http://127.0.0.1:9091/targets> is "up" and <http://127.0.0.1:3001> shows prices. `BackupOverdue` and `RestoreTestOverdue` fire until you run [`backup.sh` and its test](market-data/docs/OPERATIONS.md#backup-and-restore) once.

Settings have working defaults. The project [lists them](market-data/README.md#settings).

## Commands

| Command | Purpose |
| --- | --- |
| `sh scripts/monitoring.sh` | Starts the [dashboards](http://127.0.0.1:3001), measurements, log storage and alerts of all projects; `stop` stops them |
| `sh scripts/check.sh` | Checks scripts, settings, alerts, dashboards, documentation, and that each project is connected to the monitoring. Starts and changes nothing |
| `sh market-data/scripts/dev.sh` | Starts that project. Its [README](market-data/README.md#use) has the commands to deploy, return to the version before, and back up |

> **Never run `docker compose down -v` here.** It deletes the price history with all other volumes. To stop the containers, use `docker compose --profile app --profile monitoring stop`.

## Where things are

```text
compose.yaml              the monitoring containers, and the list of projects
scripts/
  monitoring.sh           starts and stops the monitoring
  check.sh                checks this repository; GitHub runs it too
  check-docs.py           part of it: links, and alerts against runbooks and tests
monitoring/
  grafana/                Live system and System information, their playlist, data sources
  prometheus/             shared targets, alerts about the machine and the monitoring, their tests
  host/                   measures this machine, its programs and all containers
  loki/, alloy/           stores and collects logs
  alertmanager/           who is told about alerts
  blackbox/               opens pages from outside
docs/OPERATIONS.md        shared runbook: dashboards, alerts, problems, adding a project
data/                     process number and errors of the measurement of this machine; not for Git
market-data/              everything about that project
.github/workflows/        checks on every change, and publishing by hand
```

| Change | Belongs in |
| --- | --- |
| Code, database schema, settings of the service | The project's own repository, such as `../market-data` |
| How one project runs, is deployed, measured or saved | Its folder here |
| The machine, log storage, alert sending, anything that two projects need | The top: `monitoring/`, `scripts/`, `docs/` |

[Adding a project](docs/OPERATIONS.md#adding-a-project) has the steps for the next one.

## Decisions

| Decision | Reason | Price |
| --- | --- | --- |
| Docker Compose on one machine | One service and one database do not need an orchestrator | No second copy: a restart interrupts the service briefly |
| A folder for each project, joined with `include` | A project can be understood, changed or removed as a whole | Prometheus, Grafana and Alloy still need a line or mount for each project; `check.sh` names a missing one |
| Deployment apart from the code | The code can be tested without knowing how it is deployed | Two repositories must be beside each other, under fixed names |
| Deploying replaces the one container, and checks the page, prices and database before it counts as done | Only one copy may hold the ports, and "started" does not mean "works" | A short interruption. One earlier version is kept |
| Logs are read from files, not through Docker | Alloy needs no access to Docker, which would amount to full control of the machine | Each project must write log files |
| The machine is measured outside Docker | On a Mac, a container sees only Docker's virtual machine | It must be started again after a restart of the machine |
| Dashboards and alerts are files | Changes are reviewed, and a lost Grafana can be rebuilt | Changes made in the browser are not kept |

`name: market-data` in `compose.yaml` is part of the names of all volumes, also of the monitoring. Changing it starts with an empty database.

## Checks

```bash
sh scripts/check.sh
```

It ends with "Everything passed." GitHub is set up to run the same on every change, and also to build the image, deploy it, replace it with a broken version, roll back, and restore a backup.

| What | Last seen working |
| --- | --- |
| `scripts/check.sh` | 20 December 2026, on a Mac |
| All ten sources of Prometheus "up" | 20 December 2026, on a Mac |
| Backup, and its restore to an empty database | 20 December 2026, on a Mac: 2.2 MB, restored and compared in 2 s |
| The GitHub workflow as a whole | Not yet. Its run of 20 December 2026 failed: it deploys the published code of the service, which lacks version information that `deploy.sh` and the workflow expect |
| Anything on a Linux server or in production | Never |

The [shared](docs/OPERATIONS.md#what-is-observed) and the [project's](market-data/docs/OPERATIONS.md#what-is-observed) runbook list every signal, and those that are missing.

## Limits

Before this serves customers:

| Missing | Consequence today |
| --- | --- |
| A server, and HTTPS in front of it | Only this machine can open the service |
| Owners and someone on call | Every alert says `owner: unassigned` |
| An address for alerts | Alerts appear on the dashboard only. [Setting one](docs/OPERATIONS.md#alerts) |
| Backups that run by themselves, encrypted, in another place | Losing this machine loses the history |
| Monitoring on another machine | Nothing reports that this machine is down |
| Real passwords | This repository is public, and the passwords in it are for local use only. Real ones belong in files that Git ignores, or in a secret store |
| A license | None has been chosen, so others have no permission to use the code |
