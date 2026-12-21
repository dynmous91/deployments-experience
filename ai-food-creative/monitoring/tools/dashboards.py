#!/usr/bin/env python3
"""Generates the four Grafana dashboards of AI food creative into ../dashboards/. Dashboards are files, so
change this script and run it again rather than editing in Grafana:

    python3 ai-food-creative/monitoring/tools/dashboards.py

  ai-food-creative            Service and ETL pipeline: users, the two features, health, catalog, delivery
  ai-food-creative-llm        Local AI (LLM): tokens, calls, speed, queue, memory, cost, call history
  ai-food-creative-logs       Logs of the service, the pipeline and deployments
  ai-food-creative-llm-logs   Logs of the AI service and the local models

The two features are meal planning (plans, chat, calendar) and grocery lists. Requests carry only route
patterns, so a feature is derived from the route; AI calls carry a task, so a feature is derived from it.
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "dashboards"
P = {"type": "prometheus", "uid": "prometheus"}
L = {"type": "loki", "uid": "loki"}
GREEN, AMBER, RED, GREY, BLUE, PURPLE = "#0aac23", "#fbb315", "#dc3c3d", "#9c9c9c", "#5794f2", "#b877d9"
FOOD = 'service_name="ai-food-creative"'

# ---------------------------------------------------------------- features

FEATURE_ROUTES = 'route=~"/v1/(plans|conversations|meals|grocery-lists).*"'


def by_route_feature(inner):
    """Adds feature="meal planning" or "grocery lists" to series that have a route label."""
    return (f'label_replace(label_replace({inner}, "feature", "meal planning", "route", "/v1/(plans|conversations|meals).*"),'
            f' "feature", "grocery lists", "route", "/v1/grocery-lists.*")')


def by_task_feature(inner):
    """Adds the feature an AI task serves: menu and action plan meals, ingredient reads grocery lines,
    embedding ranks recipes for both."""
    return (f'label_replace(label_replace(label_replace({inner}, "feature", "meal planning", "task", "menu|action"),'
            f' "feature", "grocery lists", "task", "ingredient"), "feature", "recipe search", "task", "embedding")')


# ---------------------------------------------------------------- building blocks


class Board:
    def __init__(self):
        self.panels, self.y, self.next_id = [], 0, 0

    def nid(self):
        self.next_id += 1
        return self.next_id

    def row(self, title):
        self.panels.append({"id": self.nid(), "type": "row", "title": title, "collapsed": False,
                            "gridPos": {"x": 0, "y": self.y, "w": 24, "h": 1}, "panels": []})
        self.y += 1

    def add(self, kind, title, desc, targets, x, w, h, unit="none", th=None, extra=None, opts=None, dy=0, **more):
        for i, target in enumerate(targets):
            target["refId"] = chr(65 + i)
        panel = {"id": self.nid(), "type": kind, "title": title, "description": desc, "datasource": targets[0]["datasource"],
                 "gridPos": {"x": x, "y": self.y + dy, "w": w, "h": h}, "targets": targets,
                 "fieldConfig": {"defaults": {"unit": unit, "noValue": "No data",
                                              "color": {"mode": "thresholds" if th else "palette-classic"},
                                              "thresholds": th or steps((GREY, None))}, "overrides": []}}
        if extra:
            panel["fieldConfig"]["defaults"].update(extra)
        if opts:
            panel["options"] = opts
        panel.update(more)
        self.panels.append(panel)
        return panel

    def down(self, h):
        self.y += h


def t(expr, legend="", instant=False, ds=P, interval=None):
    target = {"datasource": ds, "expr": expr, "legendFormat": legend}
    if instant:
        target.update(instant=True, range=False)
    if ds is L:
        target["queryType"] = "instant" if instant else "range"
        target["maxLines"] = 1000
    if interval:
        target["interval"] = interval
    return target


def steps(*pairs):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for c, v in pairs]}


UPDOWN = {"mappings": [{"type": "value", "options": {"0": {"text": "Down", "color": RED}, "1": {"text": "Up", "color": GREEN}}}]}
STAT = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "background",
        "graphMode": "none", "textMode": "value_and_name", "justifyMode": "center"}
STAT_VALUE = {**STAT, "textMode": "value"}
TS = {"legend": {"displayMode": "table", "placement": "right", "calcs": ["lastNotNull", "max"]}, "tooltip": {"mode": "multi", "sort": "desc"}}
TS_BOTTOM = {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi", "sort": "desc"}}
LOGS = {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending", "enableLogDetails": True, "dedupStrategy": "none"}
BAR_GAUGE = {"orientation": "horizontal", "displayMode": "basic", "reduceOptions": {"calcs": ["lastNotNull"], "values": False}}


def lines(th=False, stack=False, fill=8):
    custom = {"lineWidth": 2, "fillOpacity": fill, "spanNulls": True, "thresholdsStyle": {"mode": "line" if th else "off"}}
    if stack:
        custom["stacking"] = {"mode": "normal"}
    return {"custom": custom}


def bars(stack=True):
    return {"custom": {"drawStyle": "bars", "fillOpacity": 70, "lineWidth": 1, "stacking": {"mode": "normal" if stack else "none"}}}


def by_time_table():
    """Shows several series as one table: a row per timestamp, a column per series, newest first."""
    return [{"id": "joinByField", "options": {"byField": "Time", "mode": "outer"}},
            {"id": "sortBy", "options": {"sort": [{"field": "Time", "desc": True}]}}]


def loki_events(selector, columns, event=None, extra=""):
    """A Loki query whose lines become one table row each: time plus the named JSON fields of the event."""
    filters = ' | __error__=""' + (f' | fields_event="{event}"' if event else "")
    record = ",".join(f'\\"{name}\\":\\"{{{{.{field}}}}}\\"' for name, field in columns)
    return f'{{{FOOD}, {selector}}} | json{filters}{extra} | line_format "{{{record}}}"'


def events_table():
    return [{"id": "extractFields", "options": {"source": "Line", "format": "json", "replace": False, "keepTime": False}},
            {"id": "organize", "options": {"excludeByName": {"Line": True, "labels": True, "labelTypes": True, "id": True, "tsNs": True,
                                                              "level": True, "source": True, "service_name": True,
                                                              "environment": True}}},
            {"id": "sortBy", "options": {"sort": [{"field": "Time", "desc": True}]}}]


def dashboard(uid, title, description, tags, board, refresh="30s", time="now-6h", templating=None, annotations=True):
    notes = []
    if annotations:
        notes = [
            {"name": "Service started", "datasource": P, "enable": True, "iconColor": BLUE,
             "expr": "mealplan_start_time_seconds * 1000 * on (instance) group_left (revision) mealplan_build_info",
             "useValueForTime": True, "step": "30s", "titleFormat": "Service started", "textFormat": "Revision {{revision}}"},
            {"name": "Deployments", "datasource": L, "enable": True, "iconColor": PURPLE,
             "expr": f'{{{FOOD}, source="deployments"}} | json | line_format `{{{{.action}}}} {{{{.outcome}}}}: {{{{.toRevision}}}}`',
             "titleFormat": "Deployment", "instant": False}]
    for panel in board.panels:
        if panel["type"] == "table":
            panel["fieldConfig"]["defaults"]["noValue"] = "–"
        if panel.get("datasource") is L and panel["type"] == "stat":
            panel["options"] = {**panel.get("options", {}), "textMode": "value"}
    return {
        "uid": uid, "title": title, "description": description, "tags": ["ai-food-creative", *tags],
        "schemaVersion": 41, "version": 1, "editable": False, "timezone": "browser", "refresh": refresh,
        "time": {"from": time, "to": "now"}, "graphTooltip": 1,
        "links": [{"title": "AI food creative", "type": "dashboards", "tags": ["ai-food-creative"], "asDropdown": False,
                   "includeVars": False, "keepTime": True, "targetBlank": False, "icon": "external link", "tooltip": "", "url": ""},
                  {"title": "All dashboards", "type": "dashboards", "tags": [], "asDropdown": True, "includeVars": False,
                   "keepTime": True, "targetBlank": False, "icon": "external link", "tooltip": "", "url": ""}],
        "templating": {"list": templating or []},
        "annotations": {"list": notes},
        "panels": board.panels,
    }


def textbox(name, label, default=""):
    return {"type": "textbox", "name": name, "label": label, "query": default,
            "current": {"text": default, "value": default}, "options": [{"selected": True, "text": default, "value": default}], "hide": 0}


def custom(name, label, pairs, multi=False):
    """pairs: (text, value). The first one is selected."""
    query = ", ".join(f"{text} : {value}" for text, value in pairs)
    options = [{"selected": i == 0, "text": text, "value": value} for i, (text, value) in enumerate(pairs)]
    return {"type": "custom", "name": name, "label": label, "query": query, "multi": multi, "includeAll": False,
            "current": {"text": pairs[0][0], "value": pairs[0][1]}, "options": options, "hide": 0}


# ================================================================ 1. service and ETL pipeline

def service():
    b = Board()
    http = "mealplan_http_requests_total"
    dur = "mealplan_http_request_duration_seconds_bucket"

    b.row("Now: can users plan meals and make grocery lists?")
    b.add("stat", "Pages", "Opened from outside every 10 s: the planning page and /health, which fails while no catalog is live",
          [t('min(probe_success{job="food-customer-view"})', "pages", True)], 0, 3, 4, th=steps((RED, None), (GREEN, 1)), opts=STAT_VALUE, extra=UPDOWN)
    b.add("stat", "Availability, 24 h", "Share of probes that succeeded. Objective: 99.5% over 30 days (proposed)",
          [t('avg_over_time(food:available[24h])', "24 h", True)], 3, 3, 4, "percentunit", steps((RED, None), (AMBER, 0.99), (GREEN, 0.995)), opts=STAT_VALUE, extra={"decimals": 2})
    b.add("stat", "Errors", "5xx share, last 5 min. Alert: over 2% for 10 min",
          [t('food:http_error_ratio:rate5m or vector(0)', "5xx", True)], 6, 3, 4, "percentunit", steps((GREEN, None), (AMBER, 0.01), (RED, 0.02)), opts=STAT_VALUE)
    b.add("stat", "Plan p95", "95% of new plans finish within this, last 1 h. Target: 10 s",
          [t(f'histogram_quantile(0.95, sum by (le) (rate({dur}{{route="/v1/plans"}}[1h])))', "plan", True)], 9, 3, 4, "s", steps((GREEN, None), (AMBER, 8), (RED, 10)), opts=STAT_VALUE)
    b.add("stat", "Grocery list p95", "95% of new grocery lists finish within this, last 1 h. Target: 1 s",
          [t(f'histogram_quantile(0.95, sum by (le) (rate({dur}{{route="/v1/grocery-lists"}}[1h])))', "list", True)], 12, 3, 4, "s", steps((GREEN, None), (AMBER, 0.8), (RED, 1)), opts=STAT_VALUE)
    b.add("stat", "Catalog age", "Time since the live catalog version was published. Alert: no good pipeline run for 26 h",
          [t('time() - mealplan_pipeline_last_success_timestamp_seconds', "age", True)], 15, 3, 4, "s", steps((GREEN, None), (AMBER, 86400), (RED, 93600)), opts=STAT_VALUE)
    b.add("stat", "Version", "Running revision; deployments are marked on every graph",
          [t('mealplan_build_info', "{{revision}}", True)], 18, 3, 4, th=steps((BLUE, None)), opts={**STAT, "textMode": "name"})
    b.add("stat", "Alerts firing", "This service's alerts. Runbook: ai-food-creative/docs/OPERATIONS.md#alerts",
          [t('count(ALERTS{alertstate="firing",service="ai-food-creative"}) or vector(0)', "alerts", True)], 21, 3, 4, th=steps((GREEN, None), (RED, 1)), opts=STAT_VALUE)
    b.down(4)

    b.row("Features: meal planning versus grocery lists")
    b.add("timeseries", "Requests per minute, by feature", "Meal planning: plans, chat, saved meals. Grocery lists: making, reading, ticking off and sharing lists",
          [t(f'sum by (feature) ({by_route_feature(f"rate({http}{{{FEATURE_ROUTES}}}[5m])")}) * 60', "{{feature}}")], 0, 8, 8, opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Latency p95, by feature", "Targets: plans 10 s and chat 8 s (meal planning), lists 1 s (grocery lists)",
          [t(f'histogram_quantile(0.95, sum by (feature, le) ({by_route_feature(f"rate({dur}{{{FEATURE_ROUTES}}}[5m])")}))', "{{feature}}")],
          8, 8, 8, "s", opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Errors per minute, by feature", "5xx answers. 4xx are users' input and are shown in the logs dashboard",
          [t('sum by (feature) (' + by_route_feature(f'rate({http}{{{FEATURE_ROUTES},status="5xx"}}[5m])') + ') * 60', "{{feature}}")],
          16, 8, 8, opts=TS_BOTTOM, extra={**lines(), "noValue": "No errors"})
    b.down(8)
    b.add("timeseries", "Usage over time, by feature", "Requests in each bucket (10 min, or longer for long time ranges). Compare the two features over the day",
          [t(f'sum by (feature) ({by_route_feature(f"increase({http}{{{FEATURE_ROUTES}}}[$__interval])")})', "{{feature}}", interval="10m")],
          0, 12, 8, opts=TS_BOTTOM, extra=bars(stack=False), interval="10m")
    b.add("table", "Usage by feature: timestamps", "Each row is one bucket (10 min or longer): requests per feature, and how meal planning was used (buttons or chat)",
          [t(f'sum by (feature) ({by_route_feature(f"increase({http}{{{FEATURE_ROUTES}}}[$__interval])")})', "{{feature}}", interval="10m"),
           t(f'sum(increase({http}{{route=~"/v1/plans|/v1/plans/{{id}}/changes",method="POST"}}[$__interval]))', "plans from buttons", interval="10m"),
           t(f'sum(increase({http}{{route="/v1/conversations/{{id}}/messages"}}[$__interval]))', "chat messages", interval="10m"),
           t(f'sum(increase({http}{{route="/v1/grocery-lists",method="POST"}}[$__interval]))', "grocery lists made", interval="10m")],
          12, 12, 8, extra={"decimals": 0}, transformations=by_time_table(), interval="10m")
    b.down(8)
    b.add("timeseries", "Meal planning: buttons versus chat", "Plans made by tapping choices against chat messages. Chat costs more model tokens per plan",
          [t(f'sum(rate({http}{{route=~"/v1/plans|/v1/plans/{{id}}/changes",method="POST"}}[5m])) * 60', "plans and changes from buttons"),
           t(f'sum(rate({http}{{route="/v1/conversations/{{id}}/messages"}}[5m])) * 60', "chat messages")], 0, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Meal planning: who chose the meals", "LocalAi: the model chose and the plan checker kept them. Basic: rules only, when the model is missing, slow or wrong",
          [t('sum by (chosen_by) (rate(mealplan_plans_total[5m])) * 60', "{{chosen_by}}")], 8, 8, 7, opts=TS_BOTTOM, extra=lines(stack=True, fill=40))
    b.add("bargauge", "Today, by event", "Business events since midnight, from the database: plans_started, chat_messages, lists_made, list_items_to_check, too_few_recipes, unknown_words",
          [t('sort_desc(mealplan_today_events)', "{{name}}", True)], 16, 8, 7, th=steps((BLUE, None)), opts=BAR_GAUGE)
    b.down(7)

    b.row("Service health: traffic, errors, latency, saturation")
    b.add("timeseries", "Requests per second, by route", "Route patterns only; never ids or text",
          [t(f'sum by (route) (rate({http}{{route!~"/health|/metrics"}}[5m]))', "{{route}}")], 0, 8, 8, "reqps", opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Error ratio", "5xx / all answers. Alert line at 2%",
          [t('food:http_error_ratio:rate5m or sum(rate(mealplan_http_requests_total[5m])) * 0', "5xx share")], 8, 8, 8, "percentunit", steps((GREEN, None), (RED, 0.02)), opts=TS_BOTTOM, extra=lines(th=True))
    b.add("timeseries", "Latency p95, by route", "Targets: matches 0.5 s, list 1 s, chat 8 s, plan 10 s",
          [t('food:http_p95_seconds:rate5m{route!~"/health|/metrics"}', "{{route}}")], 16, 8, 8, "s", opts=TS_BOTTOM, extra=lines())
    b.down(8)
    b.add("timeseries", "Memory, containers", "Service, AI service and database. Local models are on the Local AI dashboard",
          [t('sum by (container) (host_container_memory_bytes{container=~".*food-(service|ai|postgres)-1"})', "{{container}}")], 0, 8, 7, "bytes", opts=TS_BOTTOM, extra=lines(stack=True, fill=30))
    b.add("timeseries", "CPU, containers", "Cores in use", [t('host_container_cpu_cores{container=~".*food-(service|ai|postgres)-1"}', "{{container}}")], 8, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.add("stat", "Database", "1 when the service could query its database at the last scrape",
          [t('mealplan_database_up', "database", True)], 16, 4, 4, th=steps((RED, None), (GREEN, 1)), opts=STAT_VALUE, extra=UPDOWN)
    b.add("stat", "Service memory", "Limit 256 MiB; alert at 200 MiB", [t('process_resident_memory_bytes{job="ai-food-creative"}', "service", True)],
          20, 4, 4, "bytes", steps((GREEN, None), (AMBER, 150 * 2**20), (RED, 200 * 2**20)), opts=STAT_VALUE)
    b.add("stat", "Restarts", "Container restarts", [t('sum(host_software_restarts{software=~".*food-.*"})', "restarts", True)], 16, 4, 3, th=steps((GREEN, None), (AMBER, 1), (RED, 3)), opts=STAT_VALUE, dy=4)
    b.add("stat", "Up since", "Since the service process started", [t('time() - mealplan_start_time_seconds', "up", True)], 20, 4, 3, "s", th=steps((BLUE, None)), opts=STAT_VALUE, dy=4)
    b.down(7)

    b.row("ETL data pipeline and catalog")
    b.add("stat", "Catalog version", "Live version; roll back with pipeline rollback <version>", [t('mealplan_catalog_version', "version", True)], 0, 3, 4, th=steps((BLUE, None)), opts=STAT_VALUE)
    b.add("stat", "Recipes", "Ready to plan / all live recipes", [t('mealplan_catalog_recipes', "{{state}}", True)], 3, 5, 4, th=steps((BLUE, None)), opts=STAT)
    b.add("stat", "Last run", "Result of the last run of each kind",
          [t('mealplan_pipeline_last_run_timestamp_seconds', "{{kind}}: {{result}}", True)], 8, 5, 4, th=steps((BLUE, None)), opts={**STAT, "textMode": "name"})
    b.add("stat", "Without vector", "Live recipes that search by meaning cannot rank. Alert: over 1%",
          [t('mealplan_catalog_recipes_without_vector', "recipes", True)], 13, 3, 4, th=steps((GREEN, None), (AMBER, 1)), opts=STAT_VALUE)
    b.add("stat", "Review waiting", "Ingredient wordings waiting for the reviewer at http://127.0.0.1:8191. Alert: oldest over 7 days",
          [t('mealplan_review_lines_waiting', "lines", True)], 16, 4, 4, th=steps((GREEN, None), (AMBER, 1)), opts=STAT_VALUE)
    b.add("stat", "Sync behind", "Time since the last change read from the mobile database. Empty while the change reader is not used",
          [t('time() - mealplan_sync_last_event_timestamp_seconds', "behind", True)], 20, 4, 4, "s", th=steps((GREEN, None), (AMBER, 600)), opts=STAT_VALUE,
          extra={"noValue": "Not used"})
    b.down(4)
    b.add("timeseries", "Row balance of the last run, over time", "read = loaded + set aside + left out. A jump in set aside or left out is a data quality problem in the source",
          [t('mealplan_pipeline_last_run_rows', "{{kind}} {{rows}}")], 0, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Catalog over time", "Live recipes, ready recipes and the version number. Each publish moves the version",
          [t('mealplan_catalog_recipes', "{{state}} recipes"), t('mealplan_catalog_version', "version")], 8, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Freshness and review queue", "Hours since the last good run, and wordings waiting for review",
          [t('(time() - mealplan_pipeline_last_success_timestamp_seconds) / 3600', "hours since good run"), t('mealplan_review_lines_waiting', "wordings waiting")],
          16, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.down(7)
    b.add("table", "Pipeline runs: timestamps", "Each finished run from the pipeline log: rows read, loaded, set aside, left out, and the result",
          [t(loki_events('source="pipeline"', [("run", "fields_run"), ("kind", "fields_kind"), ("result", "fields_result"), ("read", "fields_read"),
                                               ("loaded", "fields_loaded"), ("set aside", "fields_set_aside"), ("left out", "fields_left_out"), ("reason", "fields_reason")],
                         "pipeline.finished"), ds=L)], 0, 12, 7, transformations=events_table())
    b.add("table", "Pipeline steps: timestamps", "Starts, vectors and ingredient work of each run",
          [t(loki_events('source="pipeline"', [("event", "fields_event"), ("run", "fields_run"), ("missing vectors", "fields_missing"),
                                               ("asked", "fields_asked"), ("matched", "fields_matched")], extra=' | fields_event=~"pipeline.(started|vectors|vectors_missing|ingredients_asked|ingredients_waiting)"'), ds=L)],
          12, 12, 7, transformations=events_table())
    b.down(7)

    b.row("Delivery and recovery")
    b.add("table", "Deployments: timestamps", "Every attempt of scripts/deploy.sh: succeeded, failed (nothing changed) or returned (the version before runs again)",
          [t(f'{{{FOOD}, source="deployments"}} | json | line_format "{{\\"action\\":\\"{{{{.action}}}}\\",\\"outcome\\":\\"{{{{.outcome}}}}\\",\\"from\\":\\"{{{{.fromRevision}}}}\\",\\"to\\":\\"{{{{.toRevision}}}}\\"}}"', ds=L)],
          0, 12, 6, transformations=events_table())
    deploys = f'{{{FOOD}, source="deployments"}} | json'
    b.add("stat", "Change failure rate, 30 d", "Deployments that failed or returned / all deployments",
          [t(f'sum(count_over_time({deploys} | action="deploy" | outcome!="succeeded" [30d])) / sum(count_over_time({deploys} | action="deploy" [30d]))', "failed", True, L)],
          12, 4, 6, "percentunit", steps((GREEN, None), (AMBER, 0.15), (RED, 0.3)), opts=STAT_VALUE)
    b.add("stat", "Deployments, 30 d", "Deployment frequency", [t(f'sum(count_over_time({deploys} | action="deploy" [30d]))', "deploys", True, L)], 16, 4, 3, th=steps((BLUE, None)), opts=STAT_VALUE)
    b.add("stat", "Rollbacks, 30 d", "Returns to the version before", [t(f'sum(count_over_time({deploys} | action="rollback" [30d])) or vector(0)', "rollbacks", True, L)], 16, 4, 3, th=steps((BLUE, None)), opts=STAT_VALUE, dy=3)
    b.add("stat", "Last backup", "Objective: at most 24 h of data lost", [t('time() - food_backup_last_success_timestamp_seconds', "backup", True)], 20, 4, 3, "s", steps((GREEN, None), (RED, 93600)), opts=STAT_VALUE)
    b.add("stat", "Last restore test", "Every three months", [t('time() - food_restore_test_last_success_timestamp_seconds', "restore", True)], 20, 4, 3, "s", steps((GREEN, None), (RED, 92 * 86400)), opts=STAT_VALUE, dy=3)
    b.down(6)
    b.add("table", "Firing alerts", "What is wrong now. Runbook: ai-food-creative/docs/OPERATIONS.md#alerts",
          [t('ALERTS{alertstate="firing",service="ai-food-creative"}', "", True)], 0, 24, 5,
          transformations=[{"id": "labelsToFields"}, {"id": "organize", "options": {"excludeByName": {"Time": True, "Value": True, "__name__": True, "alertstate": True, "service": True}}}])
    b.down(5)
    return dashboard("ai-food-creative", "AI Food Creative · Service and ETL pipeline",
                     "Can users plan meals and make grocery lists, how the two features are used and perform, service health, the catalog ETL pipeline, and delivery. Local AI and logs have their own dashboards.",
                     ["overview", "data-process"], b)


# ================================================================ 2. local AI (LLM)

def llm():
    b = Board()
    calls, tokens, dur = "mealplan_ai_calls_total", "mealplan_ai_tokens_total", "mealplan_ai_call_duration_seconds_bucket"
    llama = 'job="food-models"'

    b.row("Now: is the local AI working?")
    b.add("stat", "Models answering", "Health of each model on the Mac. Chat and search serve users; ingredients reads grocery lines",
          [t('probe_success{job="food-models-health"}', "{{model}}", True)], 0, 6, 4, th=steps((RED, None), (GREEN, 1)), opts=STAT, extra=UPDOWN)
    b.add("stat", "Plans by local AI, 1 h", "Plans whose meals the model chose; the rest used the basic method. Alert below 90%",
          [t('sum(increase(mealplan_plans_total{chosen_by="LocalAi"}[1h])) / sum(increase(mealplan_plans_total[1h]))', "AI", True)],
          6, 3, 4, "percentunit", steps((RED, None), (AMBER, 0.8), (GREEN, 0.9)), opts=STAT_VALUE)
    b.add("stat", "Failed or late, 1 h", "AI calls that failed or missed the 9.5 s limit and fell back to rules",
          [t(f'(sum(increase({calls}{{result=~"failed|timeout"}}[1h])) or vector(0)) / sum(increase({calls}[1h]))', "failed", True)],
          9, 3, 4, "percentunit", steps((GREEN, None), (AMBER, 0.05), (RED, 0.2)), opts=STAT_VALUE)
    b.add("stat", "Tokens in time range", "Input and output tokens of the service's AI calls in the selected time range",
          [t(f'sum(increase({tokens}[$__range]))', "tokens", True)], 12, 3, 4, th=steps((BLUE, None)), opts=STAT_VALUE)
    b.add("stat", "AI calls today", "From the database, including cached answers and the pipeline's embeddings",
          [t('sum(mealplan_ai_calls_today)', "calls", True)], 15, 3, 4, th=steps((BLUE, None)), opts=STAT_VALUE)
    b.add("stat", "Model busy today", "Seconds the models worked today. Starting budget: 4 h a day",
          [t('sum(mealplan_ai_busy_seconds_today)', "busy", True)], 18, 3, 4, "s", steps((GREEN, None), (AMBER, 3 * 3600), (RED, 4 * 3600)), opts=STAT_VALUE)
    b.add("stat", "Model memory", "All llama-server processes. Budget for the whole system: 4 GB with AI running",
          [t('sum(host_process_memory_bytes{program="llama-server"})', "models", True)], 21, 3, 4, "bytes", steps((GREEN, None), (AMBER, 3 * 2**30), (RED, 3.7 * 2**30)), opts=STAT_VALUE)
    b.down(4)

    b.row("Token history")
    b.add("timeseries", "Tokens per minute, by task", "Read (input) and written (output) by each task: menu and action plan meals, ingredient reads grocery lines, embedding ranks recipes",
          [t(f'sum by (task, direction) (rate({tokens}[5m])) * 60', "{{task}} {{direction}}")], 0, 12, 8, opts=TS, extra=lines(stack=True, fill=30))
    b.add("timeseries", "Tokens over time, by feature", "Which feature uses the model: meal planning, grocery lists or recipe search",
          [t(f'sum by (feature) ({by_task_feature(f"increase({tokens}[$__interval])")})', "{{feature}}", interval="10m")], 12, 12, 8, opts=TS_BOTTOM, extra=bars(), interval="10m")
    b.down(8)
    b.add("timeseries", "Tokens per call, by task", "Average size of one call. Rules limit it: short recipe cards, at most 40 recipes, 6 messages of chat",
          [t(f'sum by (task) (increase({tokens}[15m])) / sum by (task) (increase({calls}{{result!="cached"}}[15m]))', "{{task}}")], 0, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Tokens per plan", "Menu and chat tokens per proposed plan. Target: 1,500 or less for a 3-day plan",
          [t(f'sum(increase({tokens}{{task=~"menu|action"}}[1h])) / sum(increase(mealplan_plans_total[1h]))', "tokens per plan")],
          8, 8, 7, th=steps((GREEN, None), (RED, 1500)), opts=TS_BOTTOM, extra=lines(th=True))
    b.add("timeseries", "Tokens per day, by task", "Complete days of the last week (UTC); today appears after midnight. Prometheus keeps 30 days",
          [t(f'sum by (task) (increase({tokens}[1d]))', "{{task}}", interval="1d")], 16, 8, 7, opts=TS_BOTTOM, extra=bars(), interval="1d",
          timeFrom="7d", hideTimeOverride=False)
    b.down(7)
    b.add("table", "Tokens by task: timestamps", "Each row is one bucket (10 min or longer): tokens read and written by each task",
          [t(f'sum by (task, direction) (increase({tokens}[$__interval]))', "{{task}} {{direction}}", interval="10m")], 0, 24, 7,
          extra={"decimals": 0}, transformations=by_time_table(), interval="10m")
    b.down(7)

    b.row("Usage and quality of service")
    b.add("timeseries", "Calls per minute, by task and result", "ok and cached are good; corrected means the rules fixed the answer; timeout and failed fell back to rules",
          [t(f'sum by (task, result) (rate({calls}[5m])) * 60', "{{task}} {{result}}")], 0, 8, 8, opts=TS_BOTTOM, extra=lines(stack=True, fill=30))
    b.add("timeseries", "Calls over time, by feature", "Meal planning against grocery lists against recipe search",
          [t(f'sum by (feature) ({by_task_feature(f"increase({calls}[$__interval])")})', "{{feature}}", interval="10m")], 8, 8, 8, opts=TS_BOTTOM, extra=bars(), interval="10m")
    b.add("timeseries", "AI time p50 and p95, by task", "Model time including the queue. The service gives up at 9.5 s and uses rules",
          [t(f'histogram_quantile(0.95, sum by (task, le) (rate({dur}[5m])))', "{{task}} p95"),
           t(f'histogram_quantile(0.50, sum by (task, le) (rate({dur}[5m])))', "{{task}} p50")], 16, 8, 8, "s", steps((GREEN, None), (RED, 9.5)), opts=TS_BOTTOM, extra=lines(th=True))
    b.down(8)
    b.add("heatmap", "AI time distribution", "How long calls take, all tasks. A band moving up means the model or the Mac is slowing",
          [t(f'sum by (le) (increase({dur}[$__interval]))', "{{le}}")], 0, 12, 7,
          opts={"calculate": False, "yAxis": {"unit": "s"}, "color": {"scheme": "Oranges", "mode": "scheme"}, "cellGap": 1})
    b.panels[-1]["targets"][0]["format"] = "heatmap"
    b.add("timeseries", "Cache hits and corrections", "Share of calls answered from saved results (no model time), and share the rules corrected",
          [t(f'sum(rate({calls}{{result="cached"}}[15m])) / sum(rate({calls}[15m]))', "cached"),
           t(f'sum(rate({calls}{{result="corrected"}}[15m])) / sum(rate({calls}[15m]))', "corrected")], 12, 12, 7, "percentunit", opts=TS_BOTTOM, extra=lines())
    b.down(7)

    b.row("Models (llama.cpp): speed, load and memory")
    b.add("timeseries", "Writing and reading speed", "Tokens per second spent, last 5 min, per model",
          [t(f'increase(llamacpp:tokens_predicted_total{{{llama}}}[5m]) / increase(llamacpp:tokens_predicted_seconds_total{{{llama}}}[5m])', "{{model}} writing"),
           t(f'increase(llamacpp:prompt_tokens_total{{{llama}}}[5m]) / increase(llamacpp:prompt_seconds_total{{{llama}}}[5m])', "{{model}} reading")],
          0, 8, 8, opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Model utilisation", "Share of time each model was working. Near 100%: requests queue and plans fall back to rules",
          [t(f'rate(llamacpp:tokens_predicted_seconds_total{{{llama}}}[5m]) + rate(llamacpp:prompt_seconds_total{{{llama}}}[5m])', "{{model}}")],
          8, 8, 8, "percentunit", steps((GREEN, None), (RED, 0.8)), opts=TS_BOTTOM, extra=lines(th=True))
    b.add("timeseries", "Queue", "Requests working and waiting per model. One at a time by design",
          [t(f'llamacpp:requests_processing{{{llama}}}', "{{model}} working"), t(f'llamacpp:requests_deferred{{{llama}}}', "{{model}} waiting")], 16, 8, 8, opts=TS_BOTTOM, extra=lines())
    b.down(8)
    b.add("timeseries", "Tokens per minute, per model", "Measured by llama.cpp itself: includes the pipeline's and the development copy's use, unlike the service counts",
          [t(f'rate(llamacpp:prompt_tokens_total{{{llama}}}[5m]) * 60', "{{model}} read"), t(f'rate(llamacpp:tokens_predicted_total{{{llama}}}[5m]) * 60', "{{model}} written")],
          0, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Prompt cache reuse", "Share of prompt tokens taken from the cache: fixed instructions read once. Higher is faster",
          [t(f'increase(llamacpp:prompt_tokens_cached_total{{{llama}}}[15m]) / (increase(llamacpp:prompt_tokens_cached_total{{{llama}}}[15m]) + increase(llamacpp:prompt_tokens_total{{{llama}}}[15m]))', "{{model}}")],
          8, 8, 7, "percentunit", opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Memory: models and the Mac", "llama-server memory against the 4 GB budget, and the Mac's free memory and swap. Swap slows the models",
          [t('sum(host_process_memory_bytes{program="llama-server"})', "models"), t('host_memory_available_bytes', "Mac available"), t('host_swap_used_bytes', "Mac swap used")],
          16, 8, 7, "bytes", steps((GREEN, None), (RED, 4 * 2**30)), opts=TS_BOTTOM, extra=lines(th=True))
    b.down(7)

    b.row("AI call history")
    b.add("table", "AI calls: timestamps", "Each call the service made to a model: task, model and instructions, result, time and tokens. Never the user's text",
          [t(loki_events('source="service"', [("task", "fields_task"), ("model", "fields_model"), ("result", "fields_result"), ("ms", "fields_ms"),
                                              ("tokens in", "fields_tokens_in"), ("tokens out", "fields_tokens_out"), ("request", "span_id")], "ai.call",
                         extra=' | fields_task!="embedding"'), ds=L)], 0, 14, 9, transformations=events_table())
    b.add("table", "AI unavailable: timestamps", "Calls that did not reach an answer, and why. Each one fell back to rules",
          [t(loki_events('source="service"', [("task", "fields_task"), ("result", "fields_result"), ("reason", "fields_reason")], "ai.unavailable"), ds=L)],
          14, 10, 9, transformations=events_table())
    b.down(9)
    return dashboard("ai-food-creative-llm", "AI Food Creative · Local AI (LLM)",
                     "The local models: token history and usage by task and feature, quality of service, speed, queue, memory and every call with its time. Measured by the service and by llama.cpp.",
                     ["local-ai", "llm"], b)


# ================================================================ 3. logs: service, pipeline, deployments

def logs_service():
    b = Board()
    pick = f'{{{FOOD}, source=~"$source"}} |~ "$level" |~ "$search"'
    json_logs = f'{{{FOOD}, source=~"service|pipeline"}}'

    b.row("Volume")
    b.add("timeseries", "Lines per minute, by part", "Service, pipeline and deployment record",
          [t(f'sum by (source) (count_over_time({{{FOOD}, source=~"service|pipeline|deployments"}} [1m]))', "{{source}}", ds=L)], 0, 8, 7, opts=TS_BOTTOM, extra=bars())
    b.add("timeseries", "Warnings and errors per minute", "By part and level",
          [t(f'sum by (source, level) (count_over_time({json_logs} | json | level=~"WARN|ERROR" [1m]))', "{{source}} {{level}}", ds=L)], 8, 8, 7,
          opts=TS_BOTTOM, extra={**bars(), "noValue": "None in this period"})
    b.add("timeseries", "Events per minute, by name", "plan.made, chat.answered, groceries.made, meals.saved, ai.call, pipeline.* ...",
          [t(f'sum by (fields_event) (count_over_time({json_logs} | json | fields_event!="" | fields_event!="http" [1m]))', "{{fields_event}}", ds=L)], 16, 8, 7, opts=TS_BOTTOM, extra=bars())
    b.down(7)
    b.add("timeseries", "HTTP answers per minute, by status", "From the request log. 4xx are refused inputs, such as a plan for 99 days",
          [t(f'sum by (fields_status) (count_over_time({{{FOOD}, source="service"}} | json | fields_event="http" [1m]))', "{{fields_status}}", ds=L)], 0, 12, 7, opts=TS_BOTTOM, extra=bars())
    b.add("timeseries", "Request time from the log, by route", "Average ms per route, computed from the log lines",
          [t(f'avg by (fields_route) (avg_over_time({{{FOOD}, source="service"}} | json | __error__="" | fields_event="http" | unwrap fields_ms [5m]))', "{{fields_route}}", ds=L)],
          12, 12, 7, "ms", opts=TS_BOTTOM, extra=lines())
    b.down(7)

    b.row("Events with timestamps")
    b.add("table", "HTTP requests", "Route pattern, status and time of each request; the request id joins it to its other lines",
          [t(loki_events('source="service"', [("method", "fields_method"), ("route", "fields_route"), ("status", "fields_status"), ("ms", "fields_ms"),
                                              ("request", "fields_request")], "http"), ds=L)], 0, 12, 9, transformations=events_table())
    b.add("table", "Plans made (meal planning)", "Days, meals needed, matching recipes, who chose, kept AI choices, corrections, wish met",
          [t(loki_events('source="service"', [("days", "fields_days"), ("meals", "fields_meals"), ("matching", "fields_matching"), ("chosen by", "fields_chosen_by"),
                                              ("AI kept", "fields_ai_kept"), ("corrected", "fields_corrected"), ("wish", "fields_wish"), ("wish met", "fields_wish_met")], "plan.made"), ds=L)],
          12, 12, 9, transformations=events_table())
    b.down(9)
    b.add("table", "Grocery lists made", "Recipes, excluded recipes, items and items to check",
          [t(loki_events('source="service"', [("recipes", "fields_recipes"), ("excluded", "fields_excluded"), ("items", "fields_items"), ("to check", "fields_to_check")], "groceries.made"), ds=L)],
          0, 8, 8, transformations=events_table())
    b.add("table", "Chat answers", "Action chosen, whether something changed, whether the user must confirm, whether the AI answered",
          [t(loki_events('source="service"', [("action", "fields_action"), ("changed", "fields_changed"), ("confirm", "fields_to_confirm"), ("AI", "fields_ai")], "chat.answered"), ds=L)],
          8, 8, 8, transformations=events_table())
    b.add("table", "Failures", "request.failed and other errors of the service and pipeline",
          [t(loki_events('source=~"service|pipeline"', [("source", "source"), ("event", "fields_event"), ("error", "fields_error"), ("reason", "fields_reason")],
                         extra=' | level=~"WARN|ERROR"'), ds=L)], 16, 8, 8, transformations=events_table())
    b.down(8)

    b.row("Search the lines")
    b.add("logs", "Lines", "Choose the part and level above; type a request id or any text in Search to follow one request",
          [t(pick, ds=L)], 0, 24, 14, opts=LOGS)
    b.down(14)
    templating = [
        custom("source", "Part", [("Service and pipeline", "service|pipeline"), ("Service", "service"), ("Pipeline", "pipeline"), ("Deployments", "deployments")]),
        custom("level", "Level", [("All", ".*"), ("Warnings and errors", "WARN|ERROR"), ("Errors", "ERROR")]),
        textbox("search", "Search (text or request id)"),
    ]
    return dashboard("ai-food-creative-logs", "AI Food Creative · Logs: service and ETL pipeline",
                     "Every line of the service, the pipeline and the deployment record, with timestamped tables for requests, plans, grocery lists, chat and failures. Logs never hold what a user wrote.",
                     ["logs"], b, time="now-3h", templating=templating)


# ================================================================ 4. logs: AI service and local models

def logs_llm():
    b = Board()
    ai = f'{{{FOOD}, source="ai"}} | pattern "<_> <lvl> <event> <_>" | logfmt | __error__=""'
    timing = (f'{{{FOOD}, source="model", model=~"$model"}} |= "eval time" '
              '| regexp "(?P<phase>prompt eval|eval) time = +(?P<ms>[0-9.]+) ms / +(?P<tokens>[0-9]+) tokens.*?(?P<tps>[0-9.]+) tokens per second" | __error__=""')

    b.row("Volume")
    b.add("timeseries", "Lines per minute", "AI service and each model",
          [t(f'sum by (source, model) (count_over_time({{{FOOD}, source=~"ai|model"}} [1m]))', "{{source}} {{model}}", ds=L)], 0, 8, 7, opts=TS_BOTTOM, extra=bars())
    b.add("timeseries", "AI service events per minute", "ai.answered, ai.rules, ai.ask_user, ai.bad_answer, ai.unavailable",
          [t(f'sum by (event) (count_over_time({ai} | event=~"ai\\\\..*" [1m]))', "{{event}}", ds=L)], 8, 8, 7, opts=TS_BOTTOM, extra=bars())
    b.add("timeseries", "Warnings and errors per minute", "AI service WARNING/ERROR lines and model W/E lines",
          [t(f'sum by (source) (count_over_time({{{FOOD}, source=~"ai|model"}} |~ " (WARNING|ERROR|W|E) " [1m]))', "{{source}}", ds=L)], 16, 8, 7,
          opts=TS_BOTTOM, extra={**bars(), "noValue": "None in this period"})
    b.down(7)

    b.row("Metrics from the logs, by timestamp")
    b.add("timeseries", "Writing speed from model logs", "Tokens per second of each answer, as llama.cpp printed it",
          [t(f'avg by (model) (avg_over_time({timing} | phase="eval" | unwrap tps [$__interval]))', "{{model}}", ds=L)], 0, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "Prompt size from model logs", "Tokens read per request (cached prompt parts excluded)",
          [t(f'max by (model) (max_over_time({timing} | phase="prompt eval" | unwrap tokens [$__interval]))', "{{model}}", ds=L)], 8, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.add("timeseries", "AI service answer time and tokens", "ms and tokens of each answer from the AI service log",
          [t(f'avg by (task) (avg_over_time({ai} | event="ai.answered" | unwrap ms [$__interval]))', "{{task}} ms", ds=L),
           t(f'sum by (task) (sum_over_time({ai} | event="ai.answered" | unwrap tokens_out [$__interval]))', "{{task}} tokens out", ds=L)],
          16, 8, 7, opts=TS_BOTTOM, extra=lines())
    b.down(7)
    b.add("table", "Model requests: timestamps", "Each request a model served: phase (reading the prompt or writing), time, tokens and speed",
          [t(f'{timing} | line_format "{{\\"model\\":\\"{{{{.model}}}}\\",\\"phase\\":\\"{{{{.phase}}}}\\",\\"ms\\":\\"{{{{.ms}}}}\\",\\"tokens\\":\\"{{{{.tokens}}}}\\",\\"tokens per s\\":\\"{{{{.tps}}}}\\"}}"', ds=L)],
          0, 12, 9, transformations=events_table())
    b.add("table", "AI service answers: timestamps", "Task, instructions version, action, time and tokens of each answer",
          [t(f'{ai} | event="ai.answered" | line_format "{{\\"task\\":\\"{{{{.task}}}}\\",\\"action\\":\\"{{{{.action}}}}\\",\\"ms\\":\\"{{{{.ms}}}}\\",\\"tokens in\\":\\"{{{{.tokens_in}}}}\\",\\"tokens out\\":\\"{{{{.tokens_out}}}}\\"}}"', ds=L)],
          12, 12, 9, transformations=events_table())
    b.down(9)
    b.add("table", "Rules corrections and questions: timestamps", "ai.rules: fields the rules changed in an answer. ai.ask_user: why the user was asked. ai.bad_answer: the model broke the agreed form",
          [t(f'{ai} | event=~"ai.(rules|ask_user|bad_answer|unavailable)" | line_format "{{\\"event\\":\\"{{{{.event}}}}\\",\\"action\\":\\"{{{{.action}}}}\\",\\"changed\\":\\"{{{{.changed}}}}\\",\\"why\\":\\"{{{{.why}}}}\\"}}"', ds=L)],
          0, 24, 7, transformations=events_table())
    b.down(7)

    b.row("Search the lines")
    b.add("logs", "AI service", "The Python service that turns a message, a recipe list or an ingredient line into one checked answer",
          [t(f'{{{FOOD}, source="ai"}} |~ "$search"', ds=L)], 0, 12, 14, opts=LOGS)
    b.add("logs", "Models", "llama.cpp lines of the chosen models: loading, sleeping, each request's timing",
          [t(f'{{{FOOD}, source="model", model=~"$model"}} |~ "$search"', ds=L)], 12, 12, 14, opts=LOGS)
    b.down(14)
    templating = [
        custom("model", "Model", [("All", "chat|search|ingredients"), ("Chat", "chat"), ("Search", "search"), ("Ingredients", "ingredients")]),
        textbox("search", "Search"),
    ]
    return dashboard("ai-food-creative-llm-logs", "AI Food Creative · Logs: local AI",
                     "Lines of the AI service and the local models, with speed, prompt size and answers by timestamp. Model lines are stamped when read, within seconds.",
                     ["logs", "local-ai", "llm"], b, time="now-3h", templating=templating)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, build in [("ai-food-creative", service), ("ai-food-creative-llm", llm),
                        ("ai-food-creative-logs", logs_service), ("ai-food-creative-llm-logs", logs_llm)]:
        board = build()
        (OUT / f"{name}.json").write_text(json.dumps(board, indent=1) + "\n")
        print(f"{name}.json: {len(board['panels'])} panels")
