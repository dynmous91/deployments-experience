# AI food creative: operational runbook

How to release, watch, diagnose and recover the meal planning service. [METRICS.md](METRICS.md) explains which measurements matter and why. The shared runbook is [here](../../docs/OPERATIONS.md).

## Service overview and ownership

Users plan meals for 1, 3 or 7 days, change them in a chat, save them and make grocery lists from the client's recipes. Local AI understands messages and chooses menus; rules check every answer, and when the AI is missing, slow or wrong, the basic method still answers.

| Item | Value |
| --- | --- |
| Owner | Unassigned. Every alert says `owner: unassigned` until someone is named |
| Catalog reviewer | Client catalog team, person to be named |
| Environment | `local`: one Mac, Docker Desktop, invented recipes and test users. No real sign-in, so it must not be reachable from other machines |
| Objectives (proposed) | Availability 99.5% over 30 days; plans p95 ≤ 10 s; chat p95 ≤ 8 s; match counts p95 ≤ 0.5 s; lists p95 ≤ 1 s; errors < 2%; ≥ 90% of plans chosen by local AI; at most 24 h of data lost, restored within 30 min |

## Environments and dependencies

| Part | Where | Address |
| --- | --- | --- |
| `food-service` (Rust) | Container | Pages and API http://127.0.0.1:8190 · review and `/metrics` http://127.0.0.1:8191 (private) |
| `food-ai` (Python) | Container, network `food`, 172.31.89.10 | Not published |
| `food-postgres` (PostgreSQL 18) | Container, volume `market-data_food-database` | 127.0.0.1:55441 |
| `food-pipeline` (Rust) | One-shot container, before each deployment | — |
| Local models (llama.cpp) | Directly on the Mac, for its GPU: `../ai-food-creative/scripts/models.sh` | 8093 chat, 8095 search, 8096 ingredients |
| Monitoring | Shared: Prometheus http://127.0.0.1:9091, Grafana (four dashboards below), Loki, Alertmanager | — |

The development copy (`scripts/dev.sh` of the code) uses 8090–8092 and its own database on 55433; both copies can run at once and share the models.

## Access and prerequisites

Docker Desktop with Compose, the code beside this folder as `../ai-food-creative`, its synthetic recipes (`python3 synthetic/generate.py` there, once), and the models started by `scripts/models.sh`. Passwords in `compose.yaml` open only the local containers.

## Deployment and release verification

```bash
sh ai-food-creative/scripts/deploy.sh
```

1. Builds the pair of images, service and AI, labelled with one revision (git, or a fingerprint of the code when there is no git).
2. Finds the Mac's address as containers see it, because the code accepts only IP addresses for the AI.
3. Starts the database and runs the pipeline: schema update, then a checked catalog version. A failure here stops the release and leaves the running version alone.
4. Replaces the two containers and checks that the page, `/health` with a live catalog, the API and the database connection work.
5. If they do not, starts the pair that ran before. Every attempt goes to `data/deployments.jsonl` and appears on the dashboard.

After a release, check on the dashboard: Pages Up, Errors 0%, the new Version, and Plans by local AI.

## Service health, dashboards, and alerts

| Dashboard | Address | Use it for |
| --- | --- | --- |
| Service and ETL pipeline | http://127.0.0.1:3001/d/ai-food-creative | Can users plan and make lists; meal planning against grocery lists; health; catalog pipeline runs; deployments, backups, firing alerts |
| Local AI (LLM) | http://127.0.0.1:3001/d/ai-food-creative-llm | Tokens by task and feature, calls and results, AI time, model speed, utilisation, queue, cache, memory and swap; every AI call and timeout with its time |
| Logs: service and ETL pipeline | http://127.0.0.1:3001/d/ai-food-creative-logs | Requests, plans, lists, chat answers and failures as timestamped tables; search by text or request id |
| Logs: local AI | http://127.0.0.1:3001/d/ai-food-creative-llm-logs | AI service answers and model request timings as timestamped tables; speed and prompt size from the logs |

Each dashboard links to the other three at the top. They are files: change `monitoring/tools/dashboards.py` and run it, not Grafana.

### Alerts

| Alert | Meaning | First action |
| --- | --- | --- |
| `FoodServiceUnreachable` | The page or `/health` fails from outside for 1 min; `/health` also fails while no catalog is live | `docker compose --profile app logs --tail 50 food-service`; restart it, or roll back |
| `FoodAvailabilityBudgetBurning` | Interruptions use the 30-day error budget 14× (1 h) or 6× (6 h) too fast | Compare interruptions with restarts and deployments on the dashboard |
| `FoodServiceErrors` | More than 2% of requests fail for 10 min | Check the Database panel, then the last deployment; roll back if it started then |
| `FoodSlowMatchCounts` | p95 of match counts above 0.5 s for 15 min | Database load and the service's memory |
| `FoodSlowPlans` | p95 of new plans above 10 s for 15 min | The chat model's queue and the Mac's memory pressure (Memory, whole system) |
| `FoodSlowChat` | p95 of chat answers above 8 s for 15 min | Model speed and queue; heavy programs on the Mac slow the model |
| `FoodServiceRestartsOften` | Three starts in 15 min | Read the last lines before each start; roll back |
| `FoodServiceMemoryHigh` | Service above 200 MiB for 10 min; the container stops at 256 MiB | Restart; report a leak if it grows again |
| `FoodDatabaseDown` | The service cannot query its database, or Prometheus cannot read the service | `docker compose ps food-postgres food-service` |
| `FoodLocalAiFailing` | More than 10% of plans use the basic method for 10 min | The Mac's memory, the chat model (`curl 127.0.0.1:8093/health`), then `food-ai` logs |
| `FoodAiCallsFailing` | More than 20% of AI calls fail or time out for 10 min | AI calls by task and result; restart `scripts/models.sh` if a model hangs |
| `FoodModelDown` | The chat or search model does not answer for 2 min | Start `scripts/models.sh` in `../ai-food-creative` |
| `FoodAiBusyHigh` | The models worked more than 4 h today, the starting budget | Compare with the number of plans and the cache hit rate |
| `FoodCatalogStale` | No successful pipeline run for 26 h | There is no schedule yet: run `deploy.sh`, or the pipeline, daily |
| `FoodPipelineFailed` | The last pipeline run failed or stopped | `data/logs/pipeline.log`: the failed step and rule. Users keep the current version |
| `FoodVectorsMissing` | Over 1% of live recipes cannot be ranked by meaning for 15 min | The search model, then run the pipeline again |
| `FoodReviewWaiting` | Ingredient wordings have waited more than 7 days | Ask the catalog reviewer to open http://127.0.0.1:8191 |
| `FoodBackupOverdue` | No backup for 26 h | `sh ai-food-creative/scripts/backup.sh` |
| `FoodRestoreTestOverdue` | No restore test for three months | `sh ai-food-creative/scripts/backup.sh test` |

Alerts go to the dashboard; to be told elsewhere, set an address as the [shared runbook](../../docs/OPERATIONS.md#alerts) says.

## Common failure scenarios and diagnosis

| Symptom | Likely cause | Check |
| --- | --- | --- |
| Plans say "basic method", chat offers buttons | Model stopped or the Mac is short of memory | Models answering; Memory, whole system; `logs/chat-model.log` in the code folder |
| Plans slow, then basic | Model queue: one request at a time per model | Model queue (llama.cpp), AI time p95 |
| `/health` 503 `NO_CATALOG` | The pipeline never published | `data/logs/pipeline.log` |
| Grocery lists take 10–90 s | Unknown ingredient lines have no saved AI answer yet, so each list waits for the 4B model | Pipeline steps table; `deploy.sh` now reads them in the background after a release (about 20 min for 458 lines), or run `deploy.sh suggest` |
| Model speed panels empty | The models were started without `--metrics` (before 21 December 2026) | Restart `scripts/models.sh` |
| `food-service` refuses AI addresses | `MODEL_HOST_IP` empty or a name | `deploy.sh` resolves it; check `docker compose config | grep 8093` |

Logs: `data/logs/service.log`, `ai.log`, `pipeline.log`, the local models' `logs/*-model.log` in the code folder, and in the two Logs dashboards; search a request id to follow one request through the AI calls. Logs never hold what a user wrote.

## Mitigation and recovery procedures

| Situation | Step |
| --- | --- |
| New version misbehaves | `sh ai-food-creative/scripts/deploy.sh rollback` |
| Bad catalog version | `docker compose --profile app run --rm --no-deps --entrypoint pipeline food-pipeline rollback <version>` |
| Unknown ingredient lines piled up | `sh ai-food-creative/scripts/deploy.sh suggest` (4B model, up to 20 min on a new database) |
| Service stuck | `docker compose --profile app restart food-service` |

## Rollback, backup, and restore

- Rollback starts the previous image pair without running the pipeline; schema changes only ever add, so older versions work with the newer schema. One previous pair is kept.
- `backup.sh` saves a custom-format dump in `backups/`, keeps 14, and records row counts. `backup.sh test` restores the newest into a scratch database and compares the counts. Both report to Prometheus through `data/metrics/backup.prom`.
- Copies stay on this machine; an encrypted copy elsewhere is still missing.

## Escalation and incident communication

No one is on call. For a real launch: name the owner and the catalog reviewer, set an alert address, and agree the objectives above with the client.

## Recovery verification

After any step: Pages Up, Errors back under 2%, Plans by local AI back above 90%, and the alert resolved on the dashboard.
