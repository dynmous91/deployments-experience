# Operations of the Monitoring and the Machine

For everything that is shared by all projects. What concerns one project is in its own folder: [market-data](../market-data/docs/OPERATIONS.md). Run every command in `deployments-experiments`.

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
- The clock alert needs a machine that synchronises its own clock. Docker's virtual machine always reports no difference.
- On a Linux server, change the addresses in `market-data/monitoring/targets.yml` as its comment says. Run monitoring on another machine there, so that it can report that the server is down.

## Alerts

Nobody is notified yet: alerts only appear on the dashboard. To have them sent, put the address of a webhook in a file and start the monitoring again. The file is a secret and is not committed:

```bash
echo "https://..." > monitoring/alertmanager/webhook_url && sh scripts/monitoring.sh
```

The receiver gets Alertmanager's JSON, when an alert starts and when it ends. Slack, Teams or e-mail need their own receiver in `monitoring/alertmanager/webhook.yml`.

Every alert carries `owner: unassigned`. When someone is named, change it in `monitoring/prometheus/alerts.yml`.

| Alert | Fires when | First action |
| --- | --- | --- |
| `DiskNearlyFull` | Docker's disk under 20% free, or the machine's under 10%, for 5 min | Extend the storage |
| `ClockWrong` | Over 250 ms off for 5 min | Fix time synchronisation |
| `MeasurementMissing` | A source is not measured for 5 min | Check its container and port |
| `AlertsNotSent` | The webhook refused or did not answer | Check its address; watch the dashboard until then |
| `LogsNotStored` | Log lines are lost | Check the disk, and the containers `loki` and `alloy` |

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

**What storing costs on the machine:** measurements up to 1 GB or 30 days, logs 30 days, backups as large as "Backup size" for each of up to 47 copies. All monitoring containers together may use up to about 1.8 GB of memory.

## Adding a project

1. Make a folder with its `compose.yaml`, and name it under `include` in `compose.yaml`.
2. Put its dashboards, alerts, targets and log files in `<project>/monitoring`, as in `market-data/monitoring`.
3. Add its mounts beside those of `market-data` in `compose.yaml`, and its `alerts.yml` and `targets.yml` to `monitoring/prometheus/prometheus.yml`.
4. Tag its dashboard with its own name.

Its containers appear in System information and Live system without any of this.
