# Operations of the Monitoring and the Machine

For everything that is shared by all projects. What concerns one project is in its own folder: [market-data](../market-data/docs/OPERATIONS.md). Run every command in `deployments-experiments`.

- [Responsibility and access](#responsibility-and-access) · [Dashboards](#dashboards) · [Alerts](#alerts) · [When the monitoring does not work](#when-the-monitoring-does-not-work)
- [What is observed](#what-is-observed) · [Adding a project](#adding-a-project)

## Responsibility and access

| | |
| --- | --- |
| Environment | One machine, for development. No staging or production |
| Owner, on call, escalation | Nobody is named. Whoever runs the machine answers |
| Access | An account on this machine that may use Docker. No port is reachable from elsewhere |
| If the monitoring stops | The services continue, unmeasured, and no alert can fire |
| What it keeps | Measurements and logs of 30 days. They are not backed up; losing them loses no customer data |

## Dashboards

`sh scripts/monitoring.sh` starts them at <http://127.0.0.1:3001>. It measures whichever copy of a service answers.

| Address | Purpose |
| --- | --- |
| <http://127.0.0.1:3001> | Grafana: opens the market-data dashboard, with links to Live system and System information. To sign in as `admin`, use the local password in `compose.yaml` |
| <http://127.0.0.1:9091/alerts> | Prometheus: every alert and its condition |
| <http://127.0.0.1:9091/targets> | Whether everything is being measured |

"Running version" shows the version and commit of the service. Blue lines in the graphs mark each start, so that a change in behaviour can be compared with a deployment.

General dashboards and alerts are files in `monitoring/`, those of a project in `<project>/monitoring/`. Grafana does not save changes made in the browser; edit the file, and Grafana loads it within 10 seconds. Tags say what a dashboard is about: `market-data` for the service, `system` for the machine, its log and what runs on it. The two [playlists](http://127.0.0.1:3001/playlists) show every dashboard with their tag for 30 seconds each, so a new dashboard joins by its tag; they are files too, and `scripts/monitoring.sh` loads them. After changing Prometheus settings or alerts, run `docker compose --profile monitoring restart prometheus`.

Limits of the local setup:

- "Live system" measures the machine itself, with `monitoring/host/host_metrics.py`. `scripts/monitoring.sh` starts it outside Docker, so after a restart of the machine run that script again; `MeasurementMissing` reminds you. It needs Python 3 with `psutil`, and shows the names of programs and containers, never their command lines or settings.
- On a Mac, "Docker's virtual machine" in Live system is the Linux machine in which containers run, not the Mac itself.
- On a Linux server, `host_metrics.py` listens on 127.0.0.1, which a container cannot reach there, so "Live system" stays empty and `MeasurementMissing` fires for `machine`. This has not been solved yet. `node-exporter` measures such a server itself.
- The clock alert needs a machine that synchronises its own clock. Docker's virtual machine always reports no difference.
- On a Linux server, change the addresses in `market-data/monitoring/targets.yml` as its comment says. Run monitoring on another machine there, so that it can report that the server is down.

## Alerts

Nobody is notified yet: alerts only appear on the dashboard. To have them sent, put the address of a webhook in a file and start the monitoring again. The file is a secret and is not committed:

```bash
echo "https://..." > monitoring/alertmanager/webhook_url && sh scripts/monitoring.sh
```

The receiver gets Alertmanager's JSON, when an alert starts and when it ends. Slack, Teams or e-mail need their own receiver in `monitoring/alertmanager/webhook.yml`.

Every alert links to its runbook in `runbook_url`, and carries `owner: unassigned`. When someone is named, change it in `monitoring/prometheus/alerts.yml`.

| Alert | Fires when | First action |
| --- | --- | --- |
| `DiskNearlyFull` | Docker's disk under 20% free, or the machine's under 10%, for 5 min | Extend the storage |
| `ClockWrong` | Over 250 ms off for 5 min | Fix time synchronisation |
| `MeasurementMissing` | A source is not measured for 5 min | Check its container and port |
| `MeasurementIncomplete` | One part of the measurement of the machine fails for 10 min | Read the cause in `data/host-metrics.log` |
| `AlertsNotSent` | The webhook refused or did not answer | Check its address; watch the dashboard until then |
| `LogsNotStored` | Log lines are lost | Check the disk, and the containers `loki` and `alloy` |

An alert is over when it disappears from <http://127.0.0.1:9091/alerts>. Check there after every repair, because a dashboard can look healthy when nothing is measured.

## When the monitoring does not work

| What you see | Likely cause | What to do |
| --- | --- | --- |
| "Live system" is empty | The machine was restarted, or `psutil` is missing | Run `sh scripts/monitoring.sh` again and read its messages |
| One part of "Live system" is empty | That part fails, see "Parts of the machine that are measured" in System information | Read `data/host-metrics.log`. Docker must be running |
| No prices, but the machine is measured | The service is stopped | Start it, see [market-data](../market-data/README.md#use) |
| `monitoring.sh` stops at a container | Its settings are wrong, or a port is in use | Run `sh scripts/check.sh`, then `docker compose --profile monitoring logs --tail 50 <container>` |
| A changed alert or target has no effect | Prometheus reads them when it starts | `docker compose --profile monitoring restart prometheus` |
| No new log lines | Alloy or Loki is stopped, or the disk is full | `docker compose --profile monitoring restart loki alloy`. Lines wait in the files for 14 days |

It works again when every source on <http://127.0.0.1:9091/targets> is "up".

## What is observed

| Subject | Status | Where, or why not |
| --- | --- | --- |
| Log search, following one request | Verified | Live system |
| Machine: each core, memory, swap, load, disk, network, programs | Verified on this Mac | Live system |
| Containers: processor, memory and limit, network, disk | Verified on this Mac | Live system |
| Operating system: version, build, kernel, hardware, volumes | Verified on this Mac | System information |
| Deployed software: version, state, ports, restarts, every project | Verified on this Mac | System information. Logs are collected from this service only |
| Alerts: firing, sending, ending | Verified with a test webhook | No real address is set |
| The monitoring itself | Verified | System information, live system. It runs on the same machine, so it cannot report that the machine is down |

Each project lists its own signals, such as [market-data](../market-data/docs/OPERATIONS.md#what-is-observed).

**What storing costs on the machine:** measurements up to 1 GB or 30 days, logs 30 days, backups as large as "Backup size" for each of up to 47 copies. All monitoring containers together may use up to 2 GiB of memory.

## Adding a project

1. Make a folder with its `compose.yaml`, and name it under `include` in `compose.yaml`.
2. Put its dashboards, alerts, targets and log files in `<project>/monitoring`, as in `market-data/monitoring`.
3. If its monitoring needs a folder or a database account first, create them in `<project>/scripts/prepare-monitoring.sh`. `scripts/monitoring.sh` runs it at every start, so it must be safe to repeat.
4. Add its mounts beside those of `market-data` in `compose.yaml`, and its `alerts.yml` and `targets.yml` to `monitoring/prometheus/prometheus.yml`.
5. Tag its dashboard with its own name.
6. Describe each of its alerts in `<project>/docs/OPERATIONS.md`, and link to that from `runbook_url`.
7. Test each alert in `<project>/monitoring/alerts.test.yml`, then run `sh scripts/check.sh`. It finds the project by its `compose.yaml`, and names what is not connected, not tested or not described.

Containers with the profile `monitoring` start and stop with the rest. Two things still belong to market-data only: `APP_DIR` and the environment shown with every alert in `scripts/monitoring.sh`, and the folders whose size `monitoring/host/host_metrics.py` measures.

Its containers appear in System information and Live system without any of this.
