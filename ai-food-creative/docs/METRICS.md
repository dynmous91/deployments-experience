# AI food creative: what to measure, and why

Which measurements decide whether this software works for users and for the business, how deployments are judged, and where each one is shown. Targets come from the code's [DESIGN.md](../../../ai-food-creative/docs/DESIGN.md#quality-attributes-and-measurable-targets) and are **proposed, not agreed** with the client. Baselines were measured on 21 December 2026 on the deployed containers (Apple M4, 16 GB, invented recipes, one user, real local models).

## What makes this system different

A generic web service is judged by availability, errors and latency. This one needs more, for three reasons:

1. **A fallback hides AI failure.** When the model is missing, slow or wrong, the service answers with the basic method, and HTTP stays 200 and fast. Availability and error rate then look perfect while the product's main promise, AI planning, is gone. So the share of plans chosen by AI is a first-class service indicator, not a detail.
2. **Correctness belongs to the data.** Grocery quantities are right only if the catalog is fresh, complete and reviewed. Pipeline freshness, row balance, recipes without vectors and the review queue are user-facing quality signals.
3. **The cost is local hardware, not an invoice.** "Local AI is cheaper" has to be shown in model busy time, tokens per plan and memory headroom on one Mac, compared later with an external price.

## The measurements

### 1. User-facing service levels (pages, SLOs)

| Indicator | Definition (PromQL source) | Target | Baseline | Alert |
| --- | --- | --- | --- | --- |
| Availability | Share of successful probes of `/` and `/health` (`probe_success{job="food-customer-view"}`) | 99.5% over 30 days | 100% since deploy | `FoodServiceUnreachable`, `FoodAvailabilityBudgetBurning` (multi-window burn rate) |
| Error ratio | 5xx / all requests (`mealplan_http_requests_total`) | < 2% | 0% | `FoodServiceErrors` |
| Plan latency p95 | `/v1/plans`, including the AI | ≤ 10 s, 20 users | 1.6–3.3 s, p95 2.5 s, 1 user | `FoodSlowPlans` |
| Chat latency p95 | `/v1/conversations/{id}/messages` | ≤ 8 s, 5 chatting | 3.1 s, 1 user | `FoodSlowChat` |
| Match count p95 | `/v1/plans/matches` | ≤ 0.5 s | < 5 ms | `FoodSlowMatchCounts` |
| Grocery list p95 | `/v1/grocery-lists` | ≤ 1 s | Not exercised yet | Shown, not alerted |

4xx answers are users' input and are left out of the error ratio; they still appear by route. `/health` probes fail when no catalog is live, so "the page opens" also means "a catalog is live".

### 2. AI quality of service: the hidden-failure metrics

| Indicator | Definition | Target | Baseline | Alert |
| --- | --- | --- | --- | --- |
| Plans chosen by local AI | `mealplan_plans_total{chosen_by="LocalAi"}` / all | ≥ 90% | 6 of 6 (100%) | `FoodLocalAiFailing` |
| Plans corrected by the checker | `mealplan_plans_corrected_total` / AI plans | Trend down | 0 | Shown |
| Chat understood by AI | `mealplan_chat_answers_total{ai="true"}` / all | Trend | 1 of 1 | Shown |
| AI call results | `mealplan_ai_calls_total` by task and result: ok, corrected, cached, timeout, failed | Failed + timeout < 20% | 0 failed | `FoodAiCallsFailing` |
| AI time p95 | `mealplan_ai_call_duration_seconds` by task, queue included | Under the 9.5 s limit | Menu 1.6 s mean, chat 2.3 s | Shown |
| Models answering | Probe of each llama.cpp `/health` | Chat and search up | All three up | `FoodModelDown` |
| Model speed and queue | llama.cpp `/metrics`: tokens per second spent, prompt cache reuse, requests processing and deferred | — | Scraped since the restart with `--metrics` | Shown |

What these cannot show is **whether the AI understood correctly**. That needs labelled messages: the latest offline score was 78% on 50 new messages against a 90% mark. Keep it as a release gate in QA (`npm run quality`), not as a live metric. Live proxies: undo, swaps after a plan and clarifying questions (`mealplan_today_events`).

### 3. Business results (product analytics)

Read from the `daily_measure` table, so restarts lose nothing (`mealplan_today_events{name=...}`):

| Question | Measures |
| --- | --- |
| Are people finishing? | `plans_started` → meals saved → `lists_made`; the drop between steps is the funnel |
| Are choices too limited? | `too_few_recipes`, `wish_without_close_match`, `unknown_words` |
| Are lists right? | `list_items_to_check`, `list_items_ai_matched`, `list_lines_ai_disagrees` |
| Does chat help? | `chat_messages` per saved plan, undo |

These are daily totals with no user identity: enough to see trends, not to follow a person.

### 4. Data and catalog quality

| Indicator | Target | Baseline | Alert |
| --- | --- | --- | --- |
| Age of the last good pipeline run | ≤ 26 h | Minutes; no schedule yet | `FoodCatalogStale` |
| Last run result | Published or no change | Published | `FoodPipelineFailed` |
| Row balance: read = loaded + set aside + left out | Every row accounted for | 1,400 = 1,398 + 0 + 2 | Shown |
| Recipes ready / live | Trend | 1,342 / 1,398 | Shown |
| Live recipes without a vector | ≤ 1% | 0 | `FoodVectorsMissing` |
| Ingredient wordings waiting for review | Oldest ≤ 7 days | 0 | `FoodReviewWaiting` |

### 5. Saturation, capacity and cost

| Indicator | Target | Baseline |
| --- | --- | --- |
| Whole-system memory: containers + llama-server | ≤ 4 GB with AI running, ~1 GB idle | Containers 198 MB (service 6 MB, AI 120 MB, PostgreSQL 73 MB) + models 1.40 GB = **1.6 GB** |
| Mac headroom | Swap stays near zero | 2.9 GB available, **4.3 GB of swap in use** (other projects run too) |
| Service memory | < 200 MiB (limit 256) | 12 MB |
| Tokens per plan | ≤ 1,500 for a 3-day plan | ~600 (menu, button-based) |
| Model busy time | ≤ 4 h a day to start | Seconds |
| Cache hit rate | Trend up | 0% (new database) |

Swap matters: an earlier QA run found chat p95 at 8.5 s under memory pressure. When `FoodSlowChat` fires, look at the swap and memory panels first. Cost per plan = model busy seconds × the Mac's hourly cost ÷ plans. Comparing that with an external model's token price needs the client's volumes and hardware cost, which are still unknown.

### 6. Delivery and recovery (DORA and restore)

| Indicator | Source | Baseline |
| --- | --- | --- |
| Deployment frequency | `data/deployments.jsonl` in Loki | 2 attempts |
| Change failure rate | Deployments not `succeeded` / all | 1 of 2. The first attempt failed before anything changed: port 55437 was taken by another project. The release gate stopped it, as designed |
| Time to restore | Rollback starts the previous pair without the pipeline | Not exercised yet: there is no previous version yet |
| Lead time for changes | Needs a CI system and git history | Not measured: the code has no repository yet |
| Backup age | `food_backup_last_success_timestamp_seconds` | 1.4 MB copy, fresh |
| Restore tested | `food_restore_test_last_success_timestamp_seconds` | Restored and compared in 1 s |

Recovery objectives (DESIGN.md): at most 24 h of data lost, restored within 30 min. The backup proves the first only when it runs daily, which needs a schedule.

## How deployments should be judged

A release counts as good only when all of these hold. `deploy.sh` checks the first four automatically; the rest are read on the dashboard over the next hour:

1. The schema update and catalog publication passed before anything stopped.
2. The page opens and `/health` names a live catalog.
3. The API answers for a test user.
4. `/metrics` reports the database as up.
5. The error ratio stays under 2%, with no new 5xx routes.
6. p95 for plans and chat stays within target, compared with the hour before (deployment annotations mark the change).
7. **The share of plans chosen by AI does not drop.** A broken prompt or model address passes checks 1–6 with the basic method alone.
8. Memory stays within budget, with no restarts.

If 5–8 regress: `deploy.sh rollback`, then investigate with the request ids in the logs.

## Dashboards and the reason for each

Four dashboards, linked to each other. Every metric panel has its definition and target in its (i) description.

| Dashboard | Sections | For |
| --- | --- | --- |
| **Service and ETL pipeline** (`ai-food-creative`) | Now · Features: meal planning versus grocery lists · Service health · ETL data pipeline and catalog · Delivery and recovery | On call, product owner, catalog team |
| **Local AI (LLM)** (`ai-food-creative-llm`) | Now · Token history · Usage and quality of service · Models: speed, load and memory · AI call history | On call, ML engineer, cost owner |
| **Logs: service and ETL pipeline** (`ai-food-creative-logs`) | Volume · Events with timestamps (requests, plans, lists, chat, failures) · Search | Investigation |
| **Logs: local AI** (`ai-food-creative-llm-logs`) | Volume · Metrics from the logs (speed, prompt size, answer time) · AI answers, model requests and rules corrections with timestamps · Search | Investigation of AI behaviour |

### The two features

| Feature | Requests (route) | AI tasks | Measured |
| --- | --- | --- | --- |
| Meal planning | `/v1/plans*`, `/v1/conversations*`, `/v1/meals*` | `menu`, `action` (chat model) | Requests, latency, errors, plans from buttons against chat messages, who chose the meals, tokens |
| Grocery lists | `/v1/grocery-lists*` | `ingredient` (4B model) | Requests, latency, errors, lists made, tokens |

`embedding` serves both, as recipe search. The feature is derived from the route or task in the query, so no new labels were needed.

### By timestamp

Every section has a table with one row per time: usage per feature and tokens per task in buckets (10 min, longer for long ranges), and pipeline runs, deployments, AI calls, AI timeouts, requests, plans, lists, chat answers, AI service answers and model requests as individual timestamped events. Prometheus keeps 30 days of metrics; the log files keep their lines for Loki.

### What the split dashboards showed on day one

Under 4 minutes of mixed demo traffic (21 December 2026), the Features row showed grocery list p95 at **30 s against a 1 s target** and plan p95 at **12.8 s against 10 s**. The AI call history and pipeline steps traced it to grocery lists asking the 4B model about each unknown ingredient line while the user waited, because the deployment had not read them ahead. `deploy.sh` now does that in the background after every release. 7% of AI calls timed out in that window, and the Mac had about 5 GB of swap in use.

Missing on purpose, or not yet possible:

| Gap | Reason |
| --- | --- |
| Live intent accuracy | Needs labels; measured offline in QA |
| PostgreSQL internals (connections, locks) | No exporter added. The service's database probe and latency cover user impact; add `postgres-exporter` if database load becomes a suspect |
| Python AI service's own metrics | Its effect is measured from the Rust side (calls, results, time). Its container memory and CPU come from the host collector |
| Lead time | No git repository or CI for the code yet |
| Grocery list latency baseline | Not exercised in this deployment check |
| Alerts sent anywhere | No address or owner yet; they show on the dashboard |
