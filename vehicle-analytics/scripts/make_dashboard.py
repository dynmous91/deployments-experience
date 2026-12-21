"""Writes the Grafana dashboard of vehicle analytics. Edit this file, not the JSON:

    python3 scripts/make_dashboard.py monitoring/dashboards/vehicle-analytics.json
"""
import json
import sys

P = {"type": "prometheus", "uid": "prometheus"}
L = {"type": "loki", "uid": "loki"}
GREEN, AMBER, RED, GREY, BLUE = "#0aac23", "#fbb315", "#dc3c3d", "#9c9c9c", "#5794f2"
RUNBOOK = "https://github.com/dynmous91/deployments-experience/blob/main/vehicle-analytics/docs/OPERATIONS.md"

panels = []
ids = iter(range(1, 1000))
y = 0


def row(title):
    global y
    panels.append({"id": next(ids), "type": "row", "title": title, "collapsed": False,
                   "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []})
    y += 1


def target(expr, legend="", instant=False, ds=P, ref="A", fmt=None):
    t = {"refId": ref, "datasource": ds, "expr": expr, "legendFormat": legend}
    if ds is P:
        t.update({"instant": instant, "range": not instant})
    if fmt:
        t["format"] = fmt
    return t


def steps(*pairs):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in pairs]}


def stat(x, w, h, title, desc, expr, unit="none", th=None, mappings=None, decimals=None, legend="", text="auto"):
    d = {"unit": unit, "thresholds": th or steps((None, GREY)), "color": {"mode": "thresholds"},
         "noValue": "No data"}
    d["mappings"] = (mappings or []) + [{"type": "special", "options": {"match": "null+nan", "result": {"text": "No data", "color": GREY, "index": 9}}}]
    if decimals is not None:
        d["decimals"] = decimals
    panels.append({"id": next(ids), "gridPos": {"x": x, "y": y, "w": w, "h": h}, "type": "stat", "title": title,
                   "description": desc, "datasource": P,
                   "targets": [target(e, legend, True, ref=chr(65 + i)) for i, e in enumerate(expr if isinstance(expr, list) else [expr])],
                   "fieldConfig": {"defaults": d, "overrides": []},
                   "options": {"colorMode": "value", "graphMode": "none", "textMode": text,
                               "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                               "orientation": "auto"}})


def series(x, w, h, title, desc, targets, unit="none", th=None, stack=False, bars=False, minimum=None):
    custom = {"lineWidth": 1, "fillOpacity": 10, "showPoints": "never", "spanNulls": False,
              "drawStyle": "bars" if bars else "line"}
    if stack:
        custom["stacking"] = {"mode": "normal", "group": "A"}
    if th:
        custom["thresholdsStyle"] = {"mode": "dashed"}
    d = {"unit": unit, "custom": custom, "color": {"mode": "palette-classic"}, "noValue": "No data"}
    if th:
        d["thresholds"] = th
    if minimum is not None:
        d["min"] = minimum
    panels.append({"id": next(ids), "gridPos": {"x": x, "y": y, "w": w, "h": h}, "type": "timeseries",
                   "title": title, "description": desc, "datasource": P,
                   "targets": [target(e, lg, ref=chr(65 + i)) for i, (e, lg) in enumerate(targets)],
                   "fieldConfig": {"defaults": d, "overrides": []},
                   "options": {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                               "tooltip": {"mode": "multi", "sort": "desc"}}})


def table(x, w, h, title, desc, expr, columns, rename, unit_overrides=()):
    overrides = [{"matcher": {"id": "byName", "options": name},
                  "properties": [{"id": "unit", "value": unit}]} for name, unit in unit_overrides]
    panels.append({"id": next(ids), "gridPos": {"x": x, "y": y, "w": w, "h": h}, "type": "table", "title": title,
                   "description": desc, "datasource": P,
                   "targets": [target(expr, instant=True, fmt="table")],
                   "transformations": [{"id": "organize", "options": {
                       "excludeByName": {"Time": True, "Value": "Value" not in columns, "__name__": True, "job": True},
                       "indexByName": {c: i for i, c in enumerate(columns)},
                       "renameByName": rename}}],
                   "fieldConfig": {"defaults": {"noValue": "No data"}, "overrides": overrides},
                   "options": {"showHeader": True, "cellHeight": "sm"}})


def logs(x, w, h, title, desc, expr):
    panels.append({"id": next(ids), "gridPos": {"x": x, "y": y, "w": w, "h": h}, "type": "logs", "title": title,
                   "description": desc, "datasource": L, "targets": [target(expr, ds=L)],
                   "options": {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending",
                               "enableLogDetails": True, "prettifyLogMessage": False, "dedupStrategy": "none"}})


UP = [{"type": "value", "options": {"1": {"text": "Up", "color": GREEN, "index": 0},
                                    "0": {"text": "Down", "color": RED, "index": 1}}}]
REACH = [{"type": "value", "options": {"1": {"text": "Reachable", "color": GREEN, "index": 0},
                                       "0": {"text": "Unreachable", "color": RED, "index": 1}}}]

# ------------------------------------------------------------------ now
row("Now: can owners use it, is data arriving, are trips on time")
stat(0, 6, 4, "Owner page", "The page and the owner list, opened from outside every 10 s (blackbox). Alert VehicleOwnerPageDown after 2 min",
     "vehicle_owner_view:available", mappings=REACH)
stat(6, 6, 4, "Server", "Answers on its operation port and reaches the database. Alert VehicleProgramDown, VehicleDatabaseDown",
     'min(up{job="vehicle-analytics",instance="vehicle-server"}) * on () min(vehicle_database_up{instance="vehicle-server"})', mappings=UP)
stat(12, 6, 4, "Worker", "Answers on its operation port and reaches the database",
     'min(up{job="vehicle-analytics",instance="vehicle-worker"}) * on () min(vehicle_database_up{instance="vehicle-worker"})', mappings=UP)
stat(18, 6, 4, "Last stream row", "Time since the newest row from the stream was saved. Alert VehicleNoData: over 5 min in the daytime. In the demo, rows arrive only while demo/cars.py sends",
     'time() - max(log_last_saved_timestamp_seconds{source="stream"})', unit="s", decimals=0,
     th=steps((None, GREEN), (60, AMBER), (300, RED)))
y += 4
stat(0, 6, 4, "Trips on time", "Share of trips visible within 2 minutes of their end, last 30 min. Target 95% (docs/DESIGN.md). The load test measured 62% at design load",
     "vehicle_trips:published_in_time:ratio_30m", unit="percentunit", decimals=1,
     th=steps((None, RED), (0.9, AMBER), (0.95, GREEN)))
stat(6, 6, 4, "Oldest waiting vehicle", "How long the vehicle that waits longest for its trip calculation has waited. Alert VehicleWorkDelayed: over 5 min",
     "max(work_oldest_seconds)", unit="s", decimals=0, th=steps((None, GREEN), (120, AMBER), (300, RED)))
stat(12, 6, 4, "Alerts firing", "Alerts of vehicle analytics. Conditions: vehicle-analytics/monitoring/alerts.yml; actions: docs/OPERATIONS.md#alerts",
     'count(ALERTS{alertstate="firing",alertname=~"Vehicle.*"}) or vector(0)', th=steps((None, GREEN), (1, RED)))
stat(18, 6, 4, "Error budget left", "Owner page availability over 30 days, against a proposed (not agreed) 99.5%: 1 means the whole budget is left, 0 none",
     "1 - (1 - avg_over_time(vehicle_owner_view:available[30d])) / 0.005", unit="percentunit", decimals=1,
     th=steps((None, RED), (0.25, AMBER), (0.5, GREEN)))
y += 4
table(0, 10, 5, "Running version", "From vehicle_build_info: what runs in each role. The revision is the git commit, or local-<hash of the code> when the folder has no git",
      "vehicle_build_info", ["role", "version", "revision", "environment", "instance"],
      {"role": "Role", "version": "Version", "revision": "Revision", "environment": "Environment", "instance": "Target"})
panels.append({"id": next(ids), "gridPos": {"x": 10, "y": y, "w": 14, "h": 5}, "type": "alertlist", "title": "Alerts",
               "description": "Firing and pending alerts of vehicle analytics, with their summary",
               "options": {"showOptions": "current", "maxItems": 20, "sortOrder": 1, "dashboardAlerts": False,
                           "alertName": "Vehicle", "stateFilter": {"firing": True, "pending": True},
                           "alertInstanceLabelFilter": "", "datasource": "Prometheus", "viewMode": "list"}})
y += 5

# ------------------------------------------------------------------ business flow
row("From vehicle to owner: rows, trips, warnings, result files")
series(0, 8, 7, "1. Rows received", "Rows a second from the stream and from daily files. Design load 1,500 a second",
       [('sum by (source) (rate(log_rows_total[$__rate_interval]))', "{{source}}")], unit="rowsps", minimum=0)
series(8, 8, 7, "2. Rows refused, by reason", "Refused rows a second. Alert VehicleManyRefusals: over 1% of rows for 10 min. Reasons: docs/DESIGN.md#refusals",
       [('sum by (code) (rate(log_rows_refused_total[$__rate_interval]))', "{{code}}")], unit="rowsps", stack=True, minimum=0)
series(16, 8, 7, "3. Repeated and corrected rows", "Rows we already had (repeated) and rows the daily file corrected. Repeats are harmless: a lost answer is sent again",
       [('sum by (source) (rate(log_rows_repeated_total[$__rate_interval]))', "repeated, {{source}}"),
        ('sum(rate(log_rows_changed_total[$__rate_interval]))', "corrected by file")], unit="rowsps", minimum=0)
y += 7
series(0, 8, 7, "4. Trips calculated", "Trips a minute, complete or cut off by missing data. Recalculated trips count again",
       [('sum by (complete) (rate(trips_calculated_total[$__rate_interval])) * 60', "complete: {{complete}}")], unit="none", stack=True, minimum=0)
series(8, 8, 7, "5. Trip visible after its end", "Time from ignition off until the trip is saved: 50% and 95%. Target: 95% within 2 min (dashed line). Counts only trips that end after the change that caused the calculation",
       [('histogram_quantile(0.5, sum by (le) (rate(trip_publication_delay_seconds_bucket[$__rate_interval])))', "50%"),
        ('histogram_quantile(0.95, sum by (le) (rate(trip_publication_delay_seconds_bucket[$__rate_interval])))', "95%")],
       unit="s", th=steps((None, GREEN), (120, RED)), minimum=0)
series(16, 8, 7, "6. New warnings and result files", "New health conditions a day by kind (alert VehicleConditionsJump), and result files written for the client",
       [('sum by (kind) (increase(health_conditions_total[1h]))', "warning: {{kind}}"),
        ('sum by (corrected) (increase(result_files_total[1h]))', "result files, corrected: {{corrected}}")], unit="none", bars=True, minimum=0)
y += 7
series(0, 12, 6, "Trust in the data", "Odometer values ignored, trips whose distance differs from the odometer (alert VehicleOdometerDifference), impossible values by signal",
       [('sum(increase(odometer_faults_total[1h]))', "odometer faults"),
        ('sum(increase(trips_differ_from_odometer_total[1h]))', "trip differs from odometer"),
        ('sum by (signal) (increase(log_impossible_values_total[1h]))', "impossible: {{signal}}")], unit="none", bars=True, minimum=0)
series(12, 12, 6, "Owners use it", "Pages opened, and driving histories deleted by owners (privacy). Requests a minute by route",
       [('sum by (route) (rate(vehicle_http_requests_total{surface="owners",route=~"/v1/.*"}[$__rate_interval])) * 60', "{{route}}"),
        ('sum(increase(histories_deleted_total[1h]))', "histories deleted")], unit="none", minimum=0)
y += 6

# ------------------------------------------------------------------ API (RED)
row("Owner page and input: rate, errors, duration")
series(0, 8, 7, "Requests", "Requests a second, by surface and status class. 50 page requests a second is the design load",
       [('sum by (surface, status) (rate(vehicle_http_requests_total[$__rate_interval]))', "{{surface}} {{status}}")], unit="reqps", stack=True, minimum=0)
series(8, 8, 7, "Owner API duration, 95%", "Per route. Target 0.3 s (dashed). Alert VehiclePagesSlow",
       [('histogram_quantile(0.95, sum by (le, route) (rate(vehicle_http_request_duration_seconds_bucket{surface="owners",route=~"/v1/.*"}[$__rate_interval])))', "{{route}}")],
       unit="s", th=steps((None, GREEN), (0.3, RED)), minimum=0)
series(16, 8, 7, "Batch answer time", "Time to check and save one batch from the platform: 50% and 95%. Target 95% within 0.5 s (dashed). Alert VehicleInputSlow",
       [('histogram_quantile(0.5, sum by (le) (rate(log_batch_seconds_bucket[$__rate_interval])))', "50%"),
        ('histogram_quantile(0.95, sum by (le) (rate(log_batch_seconds_bucket[$__rate_interval])))', "95%")],
       unit="s", th=steps((None, GREEN), (0.5, RED)), minimum=0)
y += 7
series(0, 8, 6, "Failed requests", "Share of requests answered with 5xx, 10 min. Alert VehicleRequestsFailing: over 2%",
       [("vehicle_requests:failed:ratio_10m", "failed")], unit="percentunit", th=steps((None, GREEN), (0.02, RED)), minimum=0)
series(8, 8, 6, "Refusals to owners and platform", "API refusals by code (NOT_FOUND includes another owner's vehicle), batches asked to come back (busy), batches without needed columns",
       [('sum by (code) (increase(api_refusals_total[$__rate_interval]))', "{{code}}"),
        ('sum(increase(log_batches_delayed_total[$__rate_interval]))', "batch busy"),
        ('sum(increase(log_format_changes_total[$__rate_interval]))', "columns missing")], unit="none", bars=True, minimum=0)
series(16, 8, 6, "In progress", "Requests being answered now, by surface. The input takes 8 batches at once and asks the rest to come back",
       [('sum by (surface) (vehicle_http_requests_in_flight)', "{{surface}}")], unit="none", minimum=0)
y += 6

# ------------------------------------------------------------------ worker
row("Worker: jobs, waiting work, recalculation")
series(0, 8, 7, "Vehicles waiting", "Vehicles due for calculation, and vehicles set aside after 5 failures (alert VehicleSetAside)",
       [("max(work_waiting)", "waiting"), ("max(work_set_aside)", "set aside")], unit="none", minimum=0)
series(8, 8, 7, "Oldest wait", "How long the longest-waiting vehicle has waited. Alert VehicleWorkDelayed at 5 min (dashed)",
       [("max(work_oldest_seconds)", "oldest")], unit="s", th=steps((None, GREEN), (300, RED)), minimum=0)
series(16, 8, 7, "One vehicle's calculation, 95%", "Reading, calculating and saving the trips of one vehicle",
       [('histogram_quantile(0.95, sum by (le) (rate(recalculation_seconds_bucket[$__rate_interval])))', "95%")], unit="s", minimum=0)
y += 7
series(0, 8, 7, "Job turns, 95% duration", "How long one turn of each job takes. A long recalculate turn means a backlog",
       [('histogram_quantile(0.95, sum by (le, exported_job) (rate(worker_job_seconds_bucket[$__rate_interval])))', "{{exported_job}}")], unit="s", minimum=0)
series(8, 8, 7, "Work done by jobs", "Items a minute: vehicles calculated, daily files read, result days written, erasures, days moved",
       [('sum by (exported_job) (rate(worker_job_items_total[$__rate_interval])) * 60', "{{exported_job}}")], unit="none", minimum=0)
series(16, 8, 7, "Job failures", "Failed turns by job. Alert VehicleJobFailing: 3 in 10 min. The log line is worker.failed",
       [('sum by (exported_job) (increase(worker_failures_total[$__rate_interval]))', "{{exported_job}}"),
        ('sum(increase(recalculations_failed_total[$__rate_interval]))', "one vehicle failed")], unit="none", bars=True, minimum=0)
y += 7
table(0, 24, 5, "Last finished turn of each job", "Seconds since each job last finished without error. Alert VehicleJobStalled: over 10 min (hourly housekeeping: 3 h)",
      "time() - worker_job_last_success_timestamp_seconds", ["exported_job", "Value"],
      {"exported_job": "Job", "Value": "Seconds since it finished"}, [("Seconds since it finished", "s")])
y += 5

# ------------------------------------------------------------------ files and storage
row("Daily files, day files, result files and storage")
stat(0, 4, 4, "Newest complete daily file", "Local day of the newest daily file read completely. Alert VehicleDailyFileMissing: yesterday's not complete by 02:00",
     "max(daily_files_newest_complete_day) * 1000 > 0", unit="dateTimeAsLocalNoDateIfToday")
stat(4, 4, 4, "Daily files not complete", "Cut off, without columns, or missing over 1% of the stream's rows. Alert VehicleDailyFileIncomplete",
     "max(daily_files_not_complete)", th=steps((None, GREEN), (1, RED)))
stat(8, 4, 4, "Newest result files", "Local day of the newest result files for the client. Alert VehicleResultFilesMissing: none for yesterday by 06:00",
     "max(result_files_newest_day) * 1000 > 0", unit="dateTimeAsLocalNoDateIfToday")
stat(12, 4, 4, "Bytes per reading", "Size of day files per reading. The experiment measured 8.1; alert VehicleFilesGrowing over 12",
     "max(day_files_bytes) / max(day_files_rows)", unit="decbytes", decimals=1, th=steps((None, GREEN), (10, AMBER), (12, RED)))
stat(16, 4, 4, "Day files", "Finished days of readings, compressed, kept 14 days in the design (38 in the demo)",
     "max(day_files_bytes)", unit="bytes")
stat(20, 4, 4, "Database", "Size of the database vehicle_analytics (postgres-exporter)",
     'max(pg_database_size_bytes{job="vehicle-database",datname="vehicle_analytics"})', unit="bytes")
y += 4
series(0, 8, 6, "Daily files read", "By result: complete, incomplete, refused", [('sum by (state) (increase(daily_files_total[1h]))', "{{state}}")], unit="none", bars=True, minimum=0)
series(8, 8, 6, "Does the stream lose rows?", "Rows found only in the daily file, and only in the stream. Alert VehicleStreamLosesRows: over 1% of a day's rows only in the file",
       [('sum(increase(log_rows_only_in_file_total[1h]))', "only in file"), ('sum(increase(log_rows_only_in_stream_total[1h]))', "only in stream")], unit="none", bars=True, minimum=0)
series(16, 8, 6, "Database connections", "Pool of each program (open, idle) and the database's own count",
       [('sum by (instance, state) (vehicle_database_connections)', "{{instance}} {{state}}"),
        ('sum(pg_stat_database_numbackends{job="vehicle-database",datname="vehicle_analytics"})', "database")], unit="none", minimum=0)
y += 6

# ------------------------------------------------------------------ resources
row("Resources: processor, memory, database")
series(0, 8, 6, "Processor", "Cores used by each container of vehicle analytics (monitoring/host/host_metrics.py)",
       [('sum by (container) (host_container_cpu_cores{container=~".*vehicle.*"})', "{{container}}")], unit="none", minimum=0)
series(8, 8, 6, "Memory against limit", "Memory of each container as a share of its limit in compose.yaml. Budget: 1 GB for all parts with 1,000 vehicles",
       [('host_container_memory_bytes{container=~".*vehicle.*"} / host_container_memory_limit_bytes{container=~".*vehicle.*"}', "{{container}}")],
       unit="percentunit", th=steps((None, GREEN), (0.8, AMBER), (0.9, RED)), minimum=0)
series(16, 8, 6, "Database work", "Transactions a second, and database answer time of the health check",
       [('sum(rate(pg_stat_database_xact_commit{job="vehicle-database",datname="vehicle_analytics"}[$__rate_interval]))', "commits/s"),
        ('sum(rate(pg_stat_database_xact_rollback{job="vehicle-database",datname="vehicle_analytics"}[$__rate_interval]))', "rollbacks/s")], unit="none", minimum=0)
y += 6

# ------------------------------------------------------------------ delivery and recovery
row("Deployments, backups and recovery")
stat(0, 4, 4, "Deployments, 30 days", "Successful deployments and rollbacks in 30 days (deployment frequency). From vehicle-analytics/data/deployments.jsonl",
     'sum(increase(deployments_total{service="vehicle-analytics",outcome="succeeded"}[30d])) or sum(deployments_total{service="vehicle-analytics",outcome="succeeded"})')
stat(4, 4, 4, "Failed deployments", "Share of all attempts that failed or returned to the version before (change fail rate), whole record",
     'sum(deployments_total{service="vehicle-analytics",outcome=~"failed|returned"}) / sum(deployments_total{service="vehicle-analytics"}) or vector(0)',
     unit="percentunit", decimals=0, th=steps((None, GREEN), (0.15, AMBER), (0.3, RED)))
stat(8, 4, 4, "Last deployment", "When the running version was put in place, and how long that took",
     'max(deployment_last_success_timestamp_seconds{service="vehicle-analytics"}) * 1000', unit="dateTimeFromNow")
stat(12, 4, 4, "Deployment took", "Build, schema, start and checks of the last successful deployment",
     'max(deployment_duration_seconds{service="vehicle-analytics"})', unit="s")
stat(16, 4, 4, "Last backup", "Age of the newest backup. Alert VehicleBackupOverdue: over 26 h. Target: at most 24 h lost",
     'time() - max(vehicle_backup_last_success_timestamp_seconds)', unit="s", decimals=0, th=steps((None, GREEN), (86400, AMBER), (93600, RED)))
stat(20, 4, 4, "Last restore test", "Age of the last proven restore. Alert VehicleRestoreTestOverdue: over 3 months. Target: restored within 1 hour",
     'time() - max(vehicle_restore_test_last_success_timestamp_seconds)', unit="s", decimals=0, th=steps((None, GREEN), (7776000, RED)))
y += 4
logs(0, 24, 6, "Deployment record", "Every deployment and rollback: outcome, step where it stopped, revisions and duration",
     '{service_name="vehicle-analytics", source="deployments"} | json | line_format `{{.time}} {{.action}} {{.outcome}} at {{.step}} in {{.durationSeconds}} s: {{.fromRevision}} -> {{.toRevision}}`')
y += 6

# ------------------------------------------------------------------ live view and simulator
row("Live view on the owner page, and the simulated cars")
stat(0, 8, 4, "Live views open", "Owner pages that follow a vehicle live (Kendaraan tab). At most 64 on one server; then BUSY",
     'sum(vehicle_live_streams)', th=steps((None, BLUE), (48, AMBER), (64, RED)))
stat(8, 8, 4, "Simulator", "demo/simulator_service.py, which the owner page starts drives with. Demo only: no alert",
     'max(up{job="vehicle-simulator"})', mappings=UP, th=steps((None, RED), (1, GREEN)))
stat(16, 8, 4, "Simulated cars driving", "Drives running now, started from the owner page", 'max(simulator_drives_running)', th=steps((None, BLUE)))
y += 4
stat(0, 8, 4, "Simulated rows sent, 1 h", "Rows the simulator delivered to the input in the last hour", 'sum(increase(simulator_rows_sent_total[1h]))', decimals=0)
stat(8, 8, 4, "Sent again, 1 h", "Batches the simulator had to send again, for example while the server restarted. Nothing is lost while it retries",
     'sum(increase(simulator_send_failures_total[1h]))', decimals=0, th=steps((None, GREEN), (1, AMBER)))
stat(16, 8, 4, "Refused simulated rows, 1 h", "Simulated rows the input refused. Above 0 means the simulator and the service disagree on the format",
     'sum(increase(simulator_rows_refused_total[1h]))', decimals=0, th=steps((None, GREEN), (1, RED)))
y += 4
series(0, 12, 7, "Rows: sent by the simulator, pushed to live views", "Simulated rows delivered to the input, and readings pushed to open owner pages, a second",
       [("sum(rate(simulator_rows_sent_total[1m]))", "sent by the simulator"), ("sum(rate(vehicle_live_rows_sent_total[1m]))", "pushed to live views")],
       unit="none", minimum=0)
logs(12, 12, 7, "Simulator and live view log", "Drives started, ended, stopped, retried; live views opened and closed",
     '{service_name="vehicle-analytics", source="service"} |~ `"event":"(simulator|simulation|live)\\.`')
y += 7

# ------------------------------------------------------------------ logs
row("Log of every step: search by event, request_id, job or vehicle")
series(0, 12, 6, "Warnings and errors by event", "Log lines at WARN or ERROR a minute, by event name",
       [], unit="none", bars=True)
panels[-1]["datasource"] = L
panels[-1]["targets"] = [target('sum by (event) (count_over_time({service_name="vehicle-analytics", source="service", level=~"WARN|ERROR"} | json event="event" [1m]))', "{{event}}", ds=L)]
series(12, 12, 6, "Steps a minute", "Log lines a minute by event: how often each process step happens",
       [], unit="none", stack=True)
panels[-1]["datasource"] = L
panels[-1]["targets"] = [target('sum by (event) (count_over_time({service_name="vehicle-analytics", source="service", role=~"$role"} | json event="event" | event!="" [1m]))', "{{event}}", ds=L)]
y += 6
logs(0, 24, 12, "Log", "Every log line of the chosen roles. Type a word in Search: an event (batch.saved), a request_id from the x-request-id header, a job (recalculate) or a vehicle number",
     '{service_name="vehicle-analytics", source="service", role=~"$role", level=~"$level"} |= "$search"')
y += 12
logs(0, 24, 8, "Errors", "Only ERROR lines, with their reason",
     '{service_name="vehicle-analytics", source="service", level="ERROR"}')
y += 8

dashboard = {
    "uid": "vehicle-analytics",
    "title": "Vehicle Analytics",
    "description": "Whether owners can use vehicle analytics, whether data arrives and becomes trips on time, the worker's jobs, files for the client, resources, deployments, backups and the log of every step. deployments-experiments/vehicle-analytics/docs/OPERATIONS.md explains the alerts and what to do.",
    "tags": ["vehicle-analytics", "overview", "data-process", "storage"],
    "schemaVersion": 41, "version": 1, "editable": False, "timezone": "browser", "refresh": "10s",
    "time": {"from": "now-1h", "to": "now"}, "graphTooltip": 1,
    "links": [
        {"title": "Dashboards", "type": "dashboards", "tags": [], "asDropdown": False, "includeVars": False, "keepTime": True,
         "targetBlank": False, "icon": "external link", "tooltip": "", "url": ""},
        {"title": "Runbook", "type": "link", "url": RUNBOOK, "targetBlank": True, "icon": "doc",
         "tooltip": "What each alert means and what to do", "tags": [], "asDropdown": False, "includeVars": False, "keepTime": False},
        {"title": "Owner page", "type": "link", "url": "http://127.0.0.1:8100", "targetBlank": True, "icon": "external link",
         "tooltip": "The page owners see", "tags": [], "asDropdown": False, "includeVars": False, "keepTime": False},
    ],
    "templating": {"list": [
        {"name": "role", "label": "Role", "type": "custom", "query": "server,worker", "multi": True, "includeAll": True,
         "allValue": ".*", "current": {"text": ["All"], "value": ["$__all"]},
         "options": [], "description": "Which program's log lines"},
        {"name": "level", "label": "Level", "type": "custom", "query": "INFO,WARN,ERROR,DEBUG", "multi": True, "includeAll": True,
         "allValue": ".*", "current": {"text": ["All"], "value": ["$__all"]}, "options": []},
        {"name": "search", "label": "Search", "type": "textbox", "query": "", "current": {"text": "", "value": ""},
         "description": "Text that a log line must contain, such as a request_id"},
    ]},
    "annotations": {"list": [
        {"name": "Program started", "datasource": P, "enable": True, "iconColor": BLUE,
         "expr": "vehicle_start_time_seconds * 1000 * on (role) group_left (version, revision) vehicle_build_info",
         "useValueForTime": True, "step": "10s", "titleFormat": "{{role}} started", "textFormat": "Version {{version}}, revision {{revision}}"},
        {"name": "Deployments", "datasource": L, "enable": True, "iconColor": "#b877d9",
         "expr": '{service_name="vehicle-analytics", source="deployments"} | json | line_format `{{.action}} {{.outcome}}: {{.toRevision}}`',
         "titleFormat": "Deployment", "instant": False},
    ]},
    "panels": panels,
}
json.dump(dashboard, open(sys.argv[1], "w"), indent=1)
print(len(panels), "panels")
