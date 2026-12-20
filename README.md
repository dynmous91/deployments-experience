# Deployments

Runs, deploys, measures and saves the experiments beside this folder. Each project has its own complete folder; only what all projects share is at the top.

| Looking for | Where |
| --- | --- |
| Everything about market-data | [market-data/](market-data/README.md), with a full inventory |
| The machine, all deployed software, log storage, alert sending | `monitoring/` and [operations](docs/OPERATIONS.md) |
| The code of a project | Its folder beside this one, such as `../market-data` |

## Get both repositories

The folder names matter, because the two refer to each other:

```bash
git clone git@github.com:dynmous91/deployments-experience.git deployments-experiments && git clone -b developments git@github.com:dynmous91/coin-market-data.git market-data
```

## Use

Run every command in this folder. Docker is required, and for the live system page Python 3 with `psutil`.

| Command | Purpose |
| --- | --- |
| `sh scripts/monitoring.sh` | Starts the [dashboards](http://127.0.0.1:3001), measurements, log storage and alerts of all projects; `stop` stops them |
| `sh market-data/scripts/dev.sh` | Starts that project. Its [README](market-data/README.md) has the commands to deploy, return to the version before, and back up |

## Contents

```text
compose.yaml              the monitoring containers, and the list of projects
scripts/monitoring.sh     starts and stops the monitoring
monitoring/
  grafana/                Live system and System information, their playlist, data sources
  prometheus/             shared targets, alerts about the machine and the monitoring, their tests
  host/                   measures this machine, its programs and all containers
  loki/, alloy/           stores and collects logs
  alertmanager/           who is told about alerts
  blackbox/               opens pages from outside
docs/OPERATIONS.md        dashboards, shared alerts, what is observed, adding a project
data/                     process number and errors of the measurement of this machine; not for Git
market-data/     everything about that project
.github/workflows/        checks on every change, and publishing by hand
```

## Things to know

- `name: market-data` in `compose.yaml` is part of the names of all volumes, also of the monitoring. Changing it starts with an empty database.
- This repository is public. The passwords in it are for local use only; real ones belong in files that Git ignores.
