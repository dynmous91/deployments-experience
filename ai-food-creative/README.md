# AI food creative deployment

Runs the meal planning service of [`../../ai-food-creative`](../../ai-food-creative/README.md) as production containers on this Mac, with monitoring, alerts, logs, backups and rollback. The local models stay on the Mac itself, for its GPU.

**Status (21 December 2026):** deployed on one Mac, with invented recipes and test users and no real sign-in. It must not be reachable from other machines. All Prometheus targets are up, including llama.cpp's own metrics. A backup was restored and compared.

## Use

Run every command in `deployments-experiments`. First start the models in the code folder (`scripts/models.sh`) and the shared monitoring (`sh scripts/monitoring.sh`).

| Command | Does |
| --- | --- |
| `sh ai-food-creative/scripts/deploy.sh` | Build, publish the catalog, replace the containers, check them, and return to the version before on failure |
| `sh ai-food-creative/scripts/deploy.sh rollback` | Start the previous pair of images |
| `sh ai-food-creative/scripts/deploy.sh suggest` | Let the 4B model read unknown ingredient lines (slow) |
| `sh ai-food-creative/scripts/backup.sh` / `backup.sh test` | Save the database / restore the newest copy and compare |
| `docker compose --profile app stop food-service food-ai` | Stop it; the database keeps its data |

| Address | What |
| --- | --- |
| http://127.0.0.1:8190 | Planning pages and API (choose "Pengguna contoh") |
| http://127.0.0.1:8191 | Ingredient review; `/metrics` for Prometheus |
| http://127.0.0.1:3001/d/ai-food-creative | Dashboard: service and ETL pipeline, the two features |
| http://127.0.0.1:3001/d/ai-food-creative-llm | Dashboard: local AI, tokens and usage |
| http://127.0.0.1:3001/d/ai-food-creative-logs | Logs: service, pipeline, deployments |
| http://127.0.0.1:3001/d/ai-food-creative-llm-logs | Logs: AI service and local models |

## Where things are

```text
compose.yaml                 food-postgres, food-pipeline, food-ai, food-service; network "food"
docker/                      the two images and the log wrapper
scripts/                     deploy, backup, prepare-monitoring
monitoring/targets.yml       service, page probes, model probes, llama.cpp metrics
monitoring/alerts.yml        19 alerts and their recording rules; alerts.test.yml proves each one
monitoring/logs.alloy        service, AI, pipeline and deployment logs to Loki
monitoring/dashboards/       four Grafana dashboards; monitoring/tools/dashboards.py generates them
docs/OPERATIONS.md           runbook and alerts
docs/METRICS.md              which measurements matter, targets, baselines and gaps
data/                        logs, deployment record, backup results; not for Git
backups/                     database copies; not for Git
```

## Decisions

| Decision | Reason | Price |
| --- | --- | --- |
| Models on the Mac, everything else in containers | llama.cpp needs the Mac's GPU, which Docker cannot use | `deploy.sh` must find the Mac's IP; the code refuses host names |
| Own ports (8190/8191) and database (55441) | The development copy keeps running beside it | Two databases with different data |
| `/metrics` written by hand in the service | Small text format; no new dependency to trust | Fewer conveniences than a client library |
| Business totals read from the database at each scrape | They survive restarts and include the separate pipeline | One small query per scrape |
| Pipeline before each release, AI ingredient reading apart | A release takes about a minute; the 4B model needs up to 20 min | Unknown lines wait for `deploy.sh suggest` |

## Limits

No schedule runs the pipeline or backups, so `FoodCatalogStale` and `FoodBackupOverdue` fire after 26 h. There is no owner, no alert address and no copy elsewhere. Rollback has not been exercised yet, because there is no previous version. The independent intent score (78%) is below the 90% mark, so this is a demonstration deployment, not production.
