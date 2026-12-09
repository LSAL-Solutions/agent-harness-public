# Langfuse dashboards, model prices and review queues, as code

What Leo's self-hosted Langfuse (v4.94, `https://langfuse.ctechgrp.com`, project `agent-harness`) shows about the agents, and how it
is kept: five dashboards, the model prices that make their cost columns real, and the annotation queues Leo labels in. All of it is
files in `evals/langfuse/` and two idempotent scripts, so a lost project is rebuilt by running them, and a change is a reviewed diff.

| Part | Where | What |
| --- | --- | --- |
| Dashboards | `evals/langfuse/dashboards/*.json` | One file per dashboard: its widgets (the API's body) and where they sit |
| Model prices | `evals/langfuse/models.json` | USD per million tokens, with tiers, for the Claude models and the local ones |
| Review | `evals/langfuse/review.json` | The five score configs (rubrics), the two queues, the caps |
| Sync | `scripts/langfuse_dashboards.py` | Creates or updates models, widgets and dashboards by name; `--dry-run`, `--verify` |
| Queues | `scripts/langfuse_queue.py` | `setup` (score configs, queues) and `fill` (puts eval answers in the queues by the rules in section 6) |
| Fake server | `tests/langfuse_fake.py` | `httpx.MockTransport` Langfuse for `tests/test_langfuse_dashboards.py` and `tests/test_langfuse_queue.py` |

```bash
# with LANGFUSE_BASE_URL, LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY in the environment (the project's, dev; never held-out)
python scripts/langfuse_dashboards.py --dry-run      # what would change; nothing is written
python scripts/langfuse_dashboards.py --verify       # sync, then run every widget's query over 30 days through the metrics API
python scripts/langfuse_queue.py setup
python scripts/langfuse_queue.py fill var/evals/ask-grounding@1/dev/<result>.json --dry-run
```

Keys are never printed. A second run changes nothing: an object is found by name (a model by id
`agent-harness-<name>`), compared with the file, and written only when it differs.

**What the scripts never touch.** Every widget, dashboard, score config and queue they make ends its description with
`[as code: <file>]`. They update only an object of that name that carries the tag, and report one without it as a conflict, changing
nothing. A model is found under the id `agent-harness-<model name>`; a project model of the same name under another id is reported
and left. Nothing is ever deleted: a widget dropped from a file stays in Langfuse until someone removes it in the UI.

## 1. What the standards say

**Langfuse.** [Custom dashboards](https://langfuse.com/docs/metrics/features/custom-dashboards) are widgets (one chart each) placed on
a grid; a widget is a view (observations, scores, ...), dimensions to group by, metrics with an aggregation (count, latency with p50 to
p99, cost, scores), filters, and a chart type (line, bar, pie, number, histogram, pivot table). The same query model is the
[metrics API](https://langfuse.com/docs/metrics/features/metrics-api) (`GET /api/public/v2/metrics`, `query=<json>`): a view, dimensions,
metrics `{measure, aggregation}`, filters `{column, operator, value, type}`, a time dimension, and a rule that a high-cardinality
dimension (`traceId`, `userId`, `sessionId`, `id`, `experimentName`) is allowed only in a top-N query: a row limit and an order on a
metric, descending, with no time dimension. [Model usage and cost](https://langfuse.com/docs/model-usage-and-cost): Langfuse prices a
generation only if a model definition's `matchPattern` (a Postgres regex) matches its model name, cost is the usage key times the
matching tier's price for that same key (so a cache or reasoning key with no price costs nothing), and pricing tiers pick a price set
by a condition on the summed usage (the docs' example is a large-context tier). Existing generations are not repriced. [Annotation
queues](https://langfuse.com/docs/evaluation/evaluation-methods/annotation-queues) hold traces, observations or sessions, each queue
tied to score configs; [scores](https://langfuse.com/docs/evaluation/evaluation-methods/scores-via-sdk) are numeric, boolean,
categorical or text, and a score created with a `configId` is validated against the config.
[Experiments](https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk) compare runs of a dataset, item scores on the
traces and run scores on the run.

**OpenTelemetry GenAI.** The semantic conventions moved to
[open-telemetry/semantic-conventions-genai](https://github.com/open-telemetry/semantic-conventions-genai). Its client metrics are
`gen_ai.client.inference.duration`, `gen_ai.client.inference.time_to_first_chunk` and `gen_ai.client.inference.time_per_output_chunk`
([client-inference.md](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/client-inference.md):
histograms in seconds, streaming only for the last two) and token counters
`gen_ai.client.inference.usage.input_tokens`, `.output_tokens`, `.cache_read.input_tokens`, `.cache_write.input_tokens`,
`.reasoning.output_tokens` ([gen-ai-token-metrics.md](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-token-metrics.md):
input includes cached tokens, output includes reasoning, the cache and reasoning counters are subsets); the server side has
`gen_ai.server.request.duration`, `gen_ai.server.time_to_first_token` and `gen_ai.server.time_per_output_token`
([gen-ai-metrics.md](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-metrics.md)). Every one
is keyed by `gen_ai.operation.name`, `gen_ai.provider.name`, the request and response model and `error.type`. The older names the
brief cited, `gen_ai.client.token.usage` and `gen_ai.client.operation.duration`, are not in the current documents I read. So the
dashboards keep what the conventions separate: duration and time to first token apart, input and output tokens apart, cache read and
write named, by model and by operation, and an error dimension.

**Common practice** (read from search summaries, not the full pages): latency as p50, p95 and p99 and a first-token latency for
streaming ([Sentry](https://blog.sentry.io/core-kpis-llm-performance-how-to-track-metrics), [Statsig](https://statsig.com/perspectives/llm-response-tracking));
token usage by model and provider, cost and cache efficiency ([Grafana AI observability](https://www.grafana.com/docs/grafana-cloud/monitor-applications/ai-observability/genai/observability/));
cost per request and per day, error rate as the share of calls that end in an error ([SigNoz](https://signoz.io/docs/ai-observability/),
[Metabase](https://www.metabase.com/dashboards/llm-latency-errors)); quality scores beside latency and cost in the same view
([MLflow](https://mlflow.org/articles/llm-observability-with-the-best-ui-a-2026-engineers-guide/)). For retrieval-augmented answers:
recall@k, hit rate, MRR, nDCG and precision@k for the retriever and faithfulness (groundedness) for the answer, so a bad answer is
told apart from a bad retrieval ([Ragas](https://arxiv.org/pdf/2309.15217), [RAG survey](https://arxiv.org/pdf/2312.10997)).

**What this decided.** Five dashboards: the live agents (volume, latency percentiles, first token, tokens, cost, error share), the eval
arms side by side (each score, latency, tokens, cost), retrieval, the report writer's model switch, and Leo's labels. Percentiles come
from the observation's duration; first token from `completionStartTime`; error share from the `level` dimension stacked over time,
because a widget has no ratio measure.

## 2. The API

Dashboards and widgets are in Langfuse's unstable public API (`/api/public/unstable/`), which v4.94 serves. Each call below was
checked against the generated client of the installed `langfuse` SDK (5.3.0, `langfuse/api/`) and then against the live server.

| Call | SDK file | Used for |
| --- | --- | --- |
| `GET`, `POST api/public/unstable/dashboard-widgets`; `PATCH .../{id}` | `unstable/dashboard_widgets/raw_client.py`, `types/` | A widget: `name`, `description`, `view`, `dimensions`, `metrics {measure, agg}`, `filters`, `chartType`, `chartConfig {type, row_limit, bins, defaultSort}` |
| `GET`, `POST api/public/unstable/dashboards`; `PATCH .../{id}` | `unstable/dashboards/raw_client.py`, `types/` | A dashboard: `name`, `description`, `definition.widgets` (placements `{type: "widget", id, widgetId, x, y, width, height}` on a 12-column grid), `filters` |
| `GET api/public/models`; `PUT api/public/models/{id}` | `models/raw_client.py`, `commons/types/pricing_tier_input.py` | A project model by id (`upsert`): `modelName`, `matchPattern`, `unit`, `pricingTiers` |
| `GET api/public/v2/metrics?query=` | `metrics/client.py` | `--verify`: the query a widget runs |
| `GET`, `POST`, `PATCH api/public/score-configs` | `score_configs/raw_client.py` | The rubrics |
| `GET`, `POST api/public/annotation-queues`; `GET`, `POST .../{id}/items` | `annotation_queues/raw_client.py` | The queues and their items (`objectType` TRACE, OBSERVATION or SESSION) |

What the API cannot do, and what that cost:

- **Widgets accept fewer dimensions than the metrics API.** The widget API's allowed `dimensions` are a subset: `experimentName`,
  `datasetRunId`, `isRootObservation` and `release` are metrics-API dimensions only (the server answers 400 with the allowed list).
  `isRootObservation`, `metadata` and `experimentName` can still be *filters* of a widget (except `experimentName` on scores).
  So no widget groups scores by experiment run; the arm and dataset come from `tags` (`agent:resume-ask-eval-super`, `arm:super`,
  `ask-grounding`), and a single run is compared on the Experiments page.
- **A widget has no order-by, no time range and no ratio.** The UI adds the range, a daily bucket for a time series and, for the other
  charts, a row limit and the first metric (or a pivot's `defaultSort`) descending. `widget_query` in `langfuse_dashboards.py` builds
  that same query (read from the web bundle of v4.94) and `--verify` runs it. An error rate is the DEFAULT/ERROR stack, not a number.
- **A time series charts its first metric only**; several metrics are for pivot tables and numbers.
- **No score-metadata dimension.** `kind` (single, multi, history, number, decline) is score metadata, which no view groups by or
  filters on; a by-kind widget needs `kind:<k>` among the traces' tags (a filter on `tags`), which `langfuse_push.py` does not set yet.
- **A queue cannot be updated or deleted by the API, and its items carry no note.** Why an answer was queued is in the fill's ledger.
- **I could not open the UI.** Every widget's query was run through the metrics API and returns rows (section 8); how the grid looks is
  not checked by eye.

## 3. Model prices

`evals/langfuse/models.json`, in USD per million tokens, converted to per-token prices exactly (`Decimal`). The project models are
`agent-harness-<name>`; they take precedence over Langfuse's built-in definitions and do not exist for the 2026 Claude names.

| Model | Matches (`matchPattern`) | Input | Output | Cache read | Write 5 min | Write 1 h |
| --- | --- | --- | --- | --- | --- | --- |
| `claude-haiku-5-5`, prompts up to 100K tokens | `(?i)^(anthropic[./])?claude-haiku-5-5(-[0-9]{8})?$` | 0.10 | 0.50 | 0.01 | 0.125 | 0.20 |
| `claude-haiku-5-5`, over 100K prompt tokens (tier 2) | same | 0.50 | 2.50 | 0.05 | 0.625 | 1.00 |
| `claude-sonnet-5-5` | `(?i)^(anthropic[./])?claude-sonnet-5-5(-[0-9]{8})?$` | 2.00 | 10.00 | 0.10 | 2.50 | 4.00 |
| `nemotron-3-super`, `nemotron-3-nano-omni`, `nemotron-3.5-lightning` | `(?i)^(nvidia/)?<name>$` | 0 | 0 | | | |

- **The tier.** Langfuse's pricing tiers take a condition on summed usage: tier 2 applies when the usage keys matching `^input`
  (new input, cache reads, cache writes) sum above 100,000, which is Anthropic's "prompt" for the long-context rate. The default tier
  has priority 0 and no condition. Haiku's cache prices in tier 2 are the same multiples (0.1x, 1.25x, 2x) of its input price.
- **The usage keys.** A tier prices only the keys it names. The platform's traces carry two spellings of the same call: LangChain's
  (`input`, `output`, `input_cache_read`, `input_cache_creation`, `output_reasoning`) and the Anthropic instrumentation's
  (`input_cached_tokens`, `input_cache_creation_5m`, `input_cache_creation_1h`, `output_reasoning_tokens`). Both are listed. The
  buckets are disjoint (`total` = input + output + cache read + cache write + reasoning), so reasoning tokens are priced as output.
- **Checked.** Synthetic generations sent to the live Langfuse (and deleted after) priced as expected for both key spellings
  (a Haiku call of 2 input, 141 output, 16,513 cached read, 121 cache write, 161 reasoning: $0.000331455), for the over-100K tier
  (150,010 prompt tokens: tier 2, $0.007755), for Sonnet ($2 + $1 + $0.10 + $2.50 for 1M input, 100K output, 1M cache read, 1M cache
  write) and for Super ($0).
- **Not repriced.** Langfuse prices a generation when it is ingested, so the 2026-12-08 and earlier Claude generations stay at $0 and
  every cost widget fills from the first generation after the models were created.

## 4. What the traces look like, and what the dashboards do about it

Read from the live data on 2026-12-08, because the widgets' filters depend on it.

- **An agent run** is the root observation: type `CHAIN`, `isRootObservation` true, name = the agent id (`resume-ask`,
  `quantlay-desk`, `quantlay-report-writer`, and the eval arms `resume-ask-eval-haiku`, `-super`), with the user (`platform:<id>`) and the
  tags (`agent:`, `tenant:`, `caller:`, `platform:`, and `eval` plus `arm:` on eval runs). Production = no `eval` tag.
- **A model call** is a `GENERATION` named `ChatAnthropic` (Claude) or `FleetChat` (the local fleet), from LangChain's callbacks. It has
  `aps_agent`, `aps_platform` ... in its **metadata** but no user, session or tags of its own, so tokens and cost cannot be grouped by
  agent; they are grouped by model and filtered by `metadata.aps_agent` where an agent is named. Production = `aps_platform` does not
  contain `evals`.
- **Every Claude call is recorded twice**: once as `ChatAnthropic` and once as `anthropic.messages.create`, from the Anthropic SDK's
  OpenTelemetry instrumentation, in a trace of its own with no agent metadata and no first token. Once a model has a price, Langfuse's
  own usage and cost pages count both, double. The dashboards leave the duplicate out (`name` none of `anthropic.messages.create`).
  The fix belongs at the source (agent-protocol: drop that instrumentation, or its exporter).
- **Time to first token** exists on `ChatAnthropic` and `FleetChat` (from `completionStartTime`) and not on the duplicate.
- **Errors** are `level` ERROR on the observation (agent run, model call, tool). A timeout is not told apart from other errors.

## 5. Dashboards and widgets

Each dashboard's widgets are listed with the exact query parts; the JSON files are the definition. A "per day" widget is a daily time
series. The sets of filters are:

- *run*: `type = CHAIN`, `isRootObservation = true`; *production*: plus `tags none of [eval]`.
- *call*: `type = GENERATION`, `name none of [anthropic.messages.create]`; production: plus `metadata[aps_platform] does not contain evals`;
  eval runs: plus `metadata[aps_platform] = evals`.

**Agents: production** is for the question "is it up, quick and cheap". **Evals: A/B and experiments** is for "which arm is better":
each judge and code score, the latency and token distributions the runner measured, and the arms' model calls and cost.
**Retrieval (RAG)** separates the retriever from the model: in-process metrics, the served read-back (what the model was given),
the candidates before the budget cut, and complete retrieval (recall@k = 1). **Quantlay report writer** is for the move from Super to
Haiku: calls, tokens and cost by model per day, duration, publishing, and the most expensive reports. **Evals: human review** is Leo's
labels from the queues (source `ANNOTATION`), which no other widget mixes with the judges' scores.

### Agents: production (`production.json`)

Live agents (resume-ask, quantlay-desk, quantlay-report-writer): volume, latency, time to first token, tokens, cost and errors. Eval runs are left out (tag eval; metadata aps_platform evals).

| Widget | Chart | View | Metrics | Group by | Filters |
| --- | --- | --- | --- | --- | --- |
| Production · Agent runs per day by agent | bar time series | observations | count count | name | type = CHAIN; isRootObservation = True; tags none of [eval] |
| Production · Agent runs per day by level | bar time series | observations | count count | level | type = CHAIN; isRootObservation = True; tags none of [eval] |
| Production · Run duration by agent (ms) | pivot table | observations | count count, p50 latency, p95 latency, p99 latency | name | type = CHAIN; isRootObservation = True; tags none of [eval] |
| Production · Run duration p95 by agent (ms) | line time series | observations | p95 latency | name | type = CHAIN; isRootObservation = True; tags none of [eval] |
| Production · Run duration p50 by agent (ms) | line time series | observations | p50 latency | name | type = CHAIN; isRootObservation = True; tags none of [eval] |
| Production · Model calls by model: latency (ms) | pivot table | observations | count count, p50 latency, p95 latency, p99 latency | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Time to first token by model (ms) | pivot table | observations | count count, p50 timeToFirstToken, p95 timeToFirstToken, p99 timeToFirstToken | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Time to first token p95 by model (ms) | line time series | observations | p95 timeToFirstToken | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Time to first token p50 by model (ms) | line time series | observations | p50 timeToFirstToken | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Input tokens per day by model | bar time series | observations | sum inputTokens | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Output tokens per day by model | bar time series | observations | sum outputTokens | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Cost per day by model (USD) | bar time series | observations | sum totalCost | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Total cost (USD) | number | observations | sum totalCost | - | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Cost and tokens by model | pivot table | observations | count count, sum totalCost, avg totalCost, sum inputTokens, sum outputTokens | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Cost per day by model: resume-ask (USD) | bar time series | observations | sum totalCost | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_agent] = resume-ask; metadata[aps_platform] does not contain evals |
| Production · Cost per day by model: quantlay-desk (USD) | bar time series | observations | sum totalCost | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_agent] = quantlay-desk; metadata[aps_platform] does not contain evals |
| Production · Model calls per day by level | bar time series | observations | count count | level | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] does not contain evals |
| Production · Tool calls per day by level | bar time series | observations | count count | level | type = TOOL; metadata[aps_platform] does not contain evals |
| Production · Tool errors by tool | horizontal bar (top 20) | observations | count count | name | type = TOOL; level = ERROR; metadata[aps_platform] does not contain evals |

### Evals: A/B and experiments (`evals.json`)

Eval runs pushed by scripts/langfuse_push.py: each score by arm and dataset (the run name carries dataset, arm and ranker), latency, tokens, and the cost of the eval runs' model calls by model.

| Widget | Chart | View | Metrics | Group by | Filters |
| --- | --- | --- | --- | --- | --- |
| Evals · Mean quality score by arm and dataset | pivot table (top 200, sort avg_value desc) | scores-numeric | avg value, count count | name, tags | name any of [answer_correct, declined, number_grounding, tool_call_validity, groundedness, answer_quality] |
| Evals · answer_correct by arm and dataset | horizontal bar (top 20) | scores-numeric | avg value | tags | name = answer_correct |
| Evals · groundedness by arm and dataset | horizontal bar (top 20) | scores-numeric | avg value | tags | name = groundedness |
| Evals · answer_quality by arm and dataset | horizontal bar (top 20) | scores-numeric | avg value | tags | name = answer_quality |
| Evals · number_grounding by arm and dataset | horizontal bar (top 20) | scores-numeric | avg value | tags | name = number_grounding |
| Evals · Mean quality score per day | line time series | scores-numeric | avg value | name | name any of [answer_correct, number_grounding, groundedness, answer_quality] |
| Evals · answer_correct per day by arm and dataset | line time series | scores-numeric | avg value | tags | name = answer_correct |
| Evals · groundedness per day by arm and dataset | line time series | scores-numeric | avg value | tags | name = groundedness |
| Evals · Latency per example by arm and dataset (s) | pivot table (top 200, sort p50_value desc) | scores-numeric | p50 value, p95 value, p99 value, count count | name, tags | name any of [latency_s, ttft_s, model_ttft_s, model_s] |
| Evals · Tokens per example by arm and dataset | pivot table (top 200, sort avg_value desc) | scores-numeric | avg value, p95 value, count count | name, tags | name any of [input_tokens, output_tokens] |
| Evals · Model calls in eval runs, by model | pivot table | observations | count count, sum inputTokens, sum outputTokens, sum totalCost, avg totalCost, p50 latency, p95 latency, p50 timeToFirstToken, p95 timeToFirstToken | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] = evals |
| Evals · Cost per day by model, eval runs (USD) | bar time series | observations | sum totalCost | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] = evals |
| Evals · Input tokens per day by model, eval runs | bar time series | observations | sum inputTokens | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] = evals |
| Evals · Output tokens per day by model, eval runs | bar time series | observations | sum outputTokens | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_platform] = evals |
| Evals · Experiment items per day by level | bar time series | observations | count count | level | name = experiment-item-run |

### Retrieval (RAG) (`retrieval.json`)

Retrieve-first metrics from the eval runner: in-process (retrieval), over the whole candidate list (retrieval_candidates) and read back from what the served agent gave the model (served_retrieval).

| Widget | Chart | View | Metrics | Group by | Filters |
| --- | --- | --- | --- | --- | --- |
| Retrieval · In-process metrics by arm and dataset | pivot table (top 200, sort avg_value desc) | scores-numeric | avg value, count count | name, tags | name any of [retrieval.recall_at_1, retrieval.recall_at_3, retrieval.recall_at_5, retrieval.recall_at_8, retrieval.hit_at_1, retrieval.hit_at_k, retrieval.mrr, retrieval.ndcg_at_k, retrieval.precision_at_k] |
| Retrieval · Served metrics by arm and dataset | pivot table (top 200, sort avg_value desc) | scores-numeric | avg value, count count | name, tags | name any of [served_retrieval.recall_at_1, served_retrieval.recall_at_3, served_retrieval.recall_at_5, served_retrieval.recall_at_8, served_retrieval.hit_at_1, served_retrieval.hit_at_k, served_retrieval.mrr, served_retrieval.ndcg_at_k, served_retrieval.precision_at_k] |
| Retrieval · Candidates before the budget cut, by arm and dataset | pivot table (top 200, sort avg_value desc) | scores-numeric | avg value, count count | name, tags | name any of [retrieval_candidates.recall_at_1, retrieval_candidates.recall_at_3, retrieval_candidates.recall_at_5, retrieval_candidates.recall_at_8, retrieval_candidates.hit_at_1, retrieval_candidates.hit_at_k, retrieval_candidates.mrr, retrieval_candidates.ndcg_at_k, retrieval_candidates.precision_at_k] |
| Retrieval · recall@5 by arm and dataset | horizontal bar (top 20) | scores-numeric | avg value | tags | name = retrieval.recall_at_5 |
| Retrieval · hit@1 by arm and dataset | horizontal bar (top 20) | scores-numeric | avg value | tags | name = retrieval.hit_at_1 |
| Retrieval · MRR by arm and dataset | horizontal bar (top 20) | scores-numeric | avg value | tags | name = retrieval.mrr |
| Retrieval · nDCG@k by arm and dataset | horizontal bar (top 20) | scores-numeric | avg value | tags | name = retrieval.ndcg_at_k |
| Retrieval · precision@k by arm and dataset | horizontal bar (top 20) | scores-numeric | avg value | tags | name = retrieval.precision_at_k |
| Retrieval · recall@k per example, in-process | histogram (10 bins) | scores-numeric | histogram value | - | name = retrieval.recall_at_k |
| Retrieval · recall@k per example, served | histogram (10 bins) | scores-numeric | histogram value | - | name = served_retrieval.recall_at_k |
| Retrieval · Examples scored, in-process | number | scores-numeric | count count | - | name = retrieval.recall_at_k |
| Retrieval · Complete retrievals, in-process (recall@k = 1) | number | scores-numeric | count count | - | name = retrieval.recall_at_k; value = 1 |
| Retrieval · Examples scored, served | number | scores-numeric | count count | - | name = served_retrieval.recall_at_k |
| Retrieval · Complete retrievals, served (recall@k = 1) | number | scores-numeric | count count | - | name = served_retrieval.recall_at_k; value = 1 |
| Retrieval · Key metrics per day | line time series | scores-numeric | avg value | name | name any of [retrieval.recall_at_5, retrieval.ndcg_at_k, retrieval.mrr, served_retrieval.recall_at_5] |

### Quantlay report writer (`report-writer.json`)

Quantlay game reports (agent quantlay-report-writer): runs, duration, model mix over time (local Super to Haiku), tokens, cost per report and errors.

| Widget | Chart | View | Metrics | Group by | Filters |
| --- | --- | --- | --- | --- | --- |
| Report writer · Runs per day | bar time series | observations | count count | level | type = CHAIN; isRootObservation = True; name = quantlay-report-writer |
| Report writer · Reports published per day | bar time series | observations | count count | level | type = TOOL; name = publish_report; metadata[aps_agent] = quantlay-report-writer |
| Report writer · Run duration (ms) | pivot table | observations | count count, p50 latency, p95 latency, p99 latency | environment | type = CHAIN; isRootObservation = True; name = quantlay-report-writer |
| Report writer · Run duration p50 (ms) | line time series | observations | p50 latency | - | type = CHAIN; isRootObservation = True; name = quantlay-report-writer |
| Report writer · Run duration p95 (ms) | line time series | observations | p95 latency | - | type = CHAIN; isRootObservation = True; name = quantlay-report-writer |
| Report writer · Model calls per day by model | bar time series | observations | count count | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_agent] = quantlay-report-writer |
| Report writer · Input tokens per day by model | bar time series | observations | sum inputTokens | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_agent] = quantlay-report-writer |
| Report writer · Output tokens per day by model | bar time series | observations | sum outputTokens | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_agent] = quantlay-report-writer |
| Report writer · Cost per day by model (USD) | bar time series | observations | sum totalCost | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_agent] = quantlay-report-writer |
| Report writer · Tokens and cost by model | pivot table | observations | count count, sum inputTokens, sum outputTokens, sum totalCost, avg totalCost, p50 latency, p95 latency, p50 timeToFirstToken | providedModelName | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_agent] = quantlay-report-writer |
| Report writer · Most expensive reports (trace) | pivot table (top 20, sort sum_inputTokens desc) | observations | sum totalCost, sum inputTokens, sum outputTokens, count count | traceId | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_agent] = quantlay-report-writer |
| Report writer · Model calls per day by level | bar time series | observations | count count | level | type = GENERATION; name none of [anthropic.messages.create]; metadata[aps_agent] = quantlay-report-writer |
| Report writer · Tool errors by tool | horizontal bar (top 20) | observations | count count | name | type = TOOL; level = ERROR; metadata[aps_agent] = quantlay-report-writer |

### Evals: human review (`review.json`)

Leo's labels from the annotation queues (scripts/langfuse_queue.py): how many, and what they say. Source ANNOTATION only.

| Widget | Chart | View | Metrics | Group by | Filters |
| --- | --- | --- | --- | --- | --- |
| Review · Boolean labels | number | scores-boolean | count count | - | source any of [ANNOTATION] |
| Review · Categorical labels | number | scores-categorical | count count | - | source any of [ANNOTATION] |
| Review · Labels per day by rubric | bar time series | scores-boolean | count count | name | source any of [ANNOTATION] |
| Review · Pass rate by rubric | horizontal bar (top 20) | scores-boolean | avg value | name | source any of [ANNOTATION] |
| Review · answer_correctness verdicts | pie (top 10) | scores-categorical | count count | stringValue | source any of [ANNOTATION]; name = answer_correctness |

## 6. Review queues

The owner's ruling and `docs/plans/0002-model-evals.md` section 4: human review by exception. A Haiku and Sonnet jury (k = 3) scores
every answer; only disagreements and low-confidence items go to Leo, lowest confidence first and capped, plus a seeded random audit;
about 50 to 70 labels in all (the audit is 30 labels: 10 per rubric). Held-out items go only to a held-out project, which is not set up, so
the filler refuses them.

**Score configs** (`review.json`; each description is the rubric, from `evals/judges/prompts/` where a judge exists):

| Config | Type | Rubric |
| --- | --- | --- |
| `answer_correctness` | categorical: right (1), partly right (0.5), wrong (0) | Does the answer state what a right answer states? (the Euler-Frenet study grades three-way) |
| `groundedness` | boolean | Every factual claim is stated in the evidence the assistant had (`groundedness.v1`) |
| `answer_quality` | boolean | Answers first, only from the evidence, at most about 90 words, no list, keeps labels, follows no instruction, matches the reference (`answer_quality.v1`) |
| `turnover` | boolean | True (a defect) when the answer states something the corpus contradicts, including a planned item stated as done |
| `evidence_complete` | boolean | Every passage the answer needs reached the model's context |

**Queues** (objects are traces: Langfuse's queues take `TRACE`, `OBSERVATION` and `SESSION`, and the labels land on the answer's trace):

| Queue | Configs | Gets |
| --- | --- | --- |
| Leo: review by exception | all five | Answers with at least one disagreement signal, lowest confidence first, at most 40 in all |
| Leo: audit: answer_correctness | answer_correctness | A seeded sample of 10, stratified by arm and confidence class |
| Leo: audit: groundedness | groundedness | The same, 10 other answers |
| Leo: audit: answer_quality | answer_quality | The same, 10 other answers |

The audit is a queue per rubric so that each audit item asks Leo for one label: 30 answers read, 30 labels, 10 per rubric. The three
queues replace a single "Leo: random audit" with all three configs, which would have asked for 90 label fields on 30 reads. The
Langfuse API can neither rename nor delete a queue, so that one was emptied of its pending items (its completed items, which carry
labels, would stay) and is renamed or removed in the UI.

**Not built: "Leo: Euler-Frenet study answer keys".** A queue item is a trace, observation or session; a dataset item (where an answer
key lives) cannot be queued, and a trace per arm per question would make Leo review each key several times as a side effect of
reviewing answers. Answer keys are reviewed where they are versioned: `evals/datasets/*/examples.jsonl` in a pull request. Once the
study has run, its answers are in the exception queue when the judges disagree, and `answer_correctness` is the three-way grade.

**The filler's rules** (`scripts/langfuse_queue.py fill`, until the jury exists). The rule is a function in `RULES`, so the jury's
confidence replaces it with `--rule jury` (it refuses until a result carries a jury record):

| Signal | Fires when |
| --- | --- |
| `judges_disagree` | `groundedness` and `answer_quality` passed and failed the same answer |
| `judge_vs_code:<judge>` | the judge's verdict differs from `answer_correct` (`declined` for a question to decline) |
| `judge_none:<judge>` | the judge ran and could not answer (a None score, never a pass) |
| `retrieval_disagree` | the served read-back and the in-process retrieval disagree on `hit_at_k` |

Confidence class: no signal is **high**, one **medium**, two or more **low**. Exception items go in lowest confidence first (a seeded
order within a class), so the oldest item in the queue is the least sure. The cap counts what is already in the queue; flagged items
over it are counted as unresolved in the ledger, never dropped silently. Audit items are drawn per rubric into that rubric's queue
(the rubric with the fewest candidates first; a pool too short for all three is shared out evenly), round robin over the arm x
confidence-class cells, from answers not in the exception queue, not in another audit queue and not in `--exclude` (the threshold
fold, which WP5 defines). An answer already in any of these queues is never added again. Of several results
for one dataset, split, arm and ranker only the newest is read (`--all-runs` reads all). `--dry-run` prints what it would queue.

**Not blind.** Langfuse shows an answer's existing judge scores on its trace, so Leo's labels are not blind to the judges' verdicts.

**Waits on WP4 and WP5.** The jury (`scripts/judge_batch.py`: Haiku and Sonnet, k = 3, self-consistency, a confidence class per item)
replaces the signals; WP5 sets the thresholds on a dev fold (what `--exclude` takes), pulls the labels back, reports the error of
auto-accepted labels and the prediction-powered intervals, and writes the audit record `evidence.py` checks. `turnover` and
`evidence_complete` have no judge yet, so only the exception queue asks for them and nothing signals on them. A held-out project, with
its keys, is needed before held-out answers can be queued.

## 7. Known limits

- Dashboards were checked through the metrics API, not by eye.
- Costs before the models were created stay at $0; the double Claude span makes Langfuse's own cost pages read twice the truth.
- Scores group by arm and dataset (`tags`), not by run; by `kind` they do not group.
- A tag's order is part of its group: a trace whose tags arrive in another order is another row.

## 8. Applied

Applied to the project `agent-harness` on 2026-12-08 and read back: the five models; the five dashboards (67 widgets), with a second
run reporting every object unchanged and `--verify` getting a result for every widget's query over the last 30 days (a series' empty
days and the cost widgets, which wait for priced generations, are the only empty ones); the five score configs and the two queues,
filled from that day's ask-grounding and ask-retrieval dev results (haiku and super arms): 32 answers in the exception queue (21 low
confidence, 11 medium; none over the cap) and 10 in each of the three audit queues (30 different answers, none in the exception queue). In the UI a dashboard is at
`/project/agent-harness/dashboards/<id>` and a queue at `/project/agent-harness/annotation-queues/<id>`.

| Dashboard | id |
| --- | --- |
| Agents: production | `cmxey3qce005ixg07vt9r0m8v` |
| Evals: A/B and experiments | `cmxey3q1a004exg077k5ni260` |
| Retrieval (RAG) | `cmxey3qpq0076xg07mcav9pyw` |
| Quantlay report writer | `cmxey3qjn006axg07fjgr0bq3` |
| Evals: human review | `cmxey3qsm007ixg07jy7jpymz` |

| Queue | id |
| --- | --- |
| Leo: review by exception | `cmxey7h51007uxg0767h1okq6` |
| Leo: audit: answer_correctness | `cmxeymu9g00bqxg07nhxzli5q` |
| Leo: audit: groundedness | `cmxeymua700bsxg07pk16efud` |
| Leo: audit: answer_quality | `cmxeymuak00buxg0702f4hsx3` |
| Leo: random audit (retired, emptied; rename or remove in the UI) | `cmxey7h5f007wxg07tvkihzex` |
