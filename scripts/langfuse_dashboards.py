#!/usr/bin/env python3
"""Langfuse dashboards and model prices, as code: creates or updates them in a self-hosted Langfuse (v4), by name, and
reads back what each widget returns. Idempotent: a second run changes nothing.

    python scripts/langfuse_dashboards.py --dry-run              # what would be created, updated or left alone; no writes
    python scripts/langfuse_dashboards.py                        # models, then widgets and dashboards
    python scripts/langfuse_dashboards.py --only models          # or `dashboards`
    python scripts/langfuse_dashboards.py --verify               # also run each widget's query through the metrics API

What it reads, from `evals/langfuse/`:

    models.json            a model price per model name (USD per million tokens, converted to Langfuse's per token) with
                           pricing tiers: Langfuse prices a usage key only when the tier names it, which is why the cache and
                           reasoning keys the platform's traces carry are listed. Haiku has a second tier above 100K prompt tokens.
    dashboards/*.json      a dashboard each: `name`, `description`, `widgets`. A widget is the API's body (`name`, `view`,
                           `dimensions`, `metrics`, `filters`, `chartType`, `chartConfig`) and a `layout` (`width`, `height`) the
                           script flows onto the 12-column grid.

What it does not touch. Every widget and dashboard it makes ends its description with `[as code: <file>]`; it updates only an
object of that name that carries the tag, and refuses (reports a conflict, changes nothing) when one of the same name does not.
Model definitions get the id `agent-harness-<model name>` and the same rule applies: a project model of the same name under
another id is reported and left. Nothing is ever deleted: a widget dropped from a file stays in Langfuse until someone removes it.

The endpoints, each checked against the generated client in the installed langfuse SDK (5.3.0, `langfuse/api/`):

    GET   api/public/unstable/dashboard-widgets       unstable/dashboard_widgets/raw_client.py   list (page, limit)
    POST  api/public/unstable/dashboard-widgets       same: name, description, view, dimensions, metrics, filters, chartType, chartConfig
    PATCH api/public/unstable/dashboard-widgets/{id}  same: any of those fields
    GET   api/public/unstable/dashboards              unstable/dashboards/raw_client.py          list (page, limit)
    POST  api/public/unstable/dashboards              same: name, description, definition {widgets: placements}, filters
    PATCH api/public/unstable/dashboards/{id}         same: any of those fields; a placement is {type: "widget", id, widgetId, x, y, width, height}
    GET   api/public/models                           models/raw_client.py                       list (page, limit)
    PUT   api/public/models/{id}                      same, `upsert`: create or replace a project model: modelName, matchPattern, unit, pricingTiers
    GET   api/public/v2/metrics?query=<json>          metrics/client.py                          the query a widget runs

The widget model (`unstable/dashboard_widgets/types/`): views `observations`, `scores-numeric`, `scores-boolean`, `scores-categorical`;
chart types `LINE_TIME_SERIES`, `AREA_TIME_SERIES`, `BAR_TIME_SERIES`, `HORIZONTAL_BAR`, `VERTICAL_BAR`, `PIE`, `NUMBER`, `HISTOGRAM`,
`PIVOT_TABLE`; aggregations `sum avg count max min p50 p75 p90 p95 p99 histogram uniq`. A widget has no ratio measure, no order-by
and no time range: the UI adds the range, a daily bucket for time series, and for the other charts a `row_limit` and the first
metric (or a pivot's `defaultSort`) descending. `--verify` builds the same query (`widget_query`, read from the web bundle of v4.94).
"""

import argparse
import json
import math
import re
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import langfuse_push as lfp  # noqa: E402  the same client: basic auth, retries, the SystemExit on refused keys

DEFINITIONS = HERE.parent / "evals" / "langfuse"
MODEL_ID_PREFIX = "agent-harness-"
GRID_COLUMNS = 12
PAGE = 50
TIME_SERIES = ("LINE_TIME_SERIES", "AREA_TIME_SERIES", "BAR_TIME_SERIES")


# ---- definitions ----

def per_token(per_million):
    """USD per million tokens as USD per token, exactly (0.1 per million is 1e-07, not 1.0000000000000001e-07)."""
    return float(Decimal(str(per_million)) / Decimal(1_000_000))


def load_models(path=None):
    """The model definitions in the API's shape: `modelName`, `matchPattern`, `unit`, `pricingTiers` with per-token prices."""
    found = json.loads(Path(path or DEFINITIONS / "models.json").read_text(encoding="utf-8"))["models"]
    models = []
    for m in found:
        tiers = [{"name": t["name"], "isDefault": bool(t.get("isDefault")), "priority": t["priority"],
                  "conditions": t.get("conditions", []),
                  "prices": {key: per_token(price) for key, price in t["prices_per_million"].items()}} for t in m["tiers"]]
        models.append({"modelName": m["modelName"], "matchPattern": m["matchPattern"], "unit": m.get("unit", "TOKENS"),
                       "pricingTiers": tiers})
    return models


def load_dashboards(directory=None):
    """Every `dashboards/*.json`, with its file name; a widget name used twice is refused (widgets are project-wide, found by name)."""
    directory = Path(directory or DEFINITIONS / "dashboards")
    dashboards, seen = [], {}
    for path in sorted(directory.glob("*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        d["file"] = path.name
        for w in d["widgets"]:
            if w["name"] in seen:
                raise SystemExit(f"the widget {w['name']!r} is in {seen[w['name']]} and {path.name}: widget names are unique")
            seen[w["name"]] = path.name
        dashboards.append(d)
    return dashboards


def tag_of(dashboard):
    return f"[as code: evals/langfuse/dashboards/{dashboard['file']}]"


def described(text, tag):
    return f"{text} {tag}".strip()


def widget_body(widget, tag):
    """The body of a create or update: the widget's own fields, the tag on its description, and a chart config that always names the type."""
    body = {"name": widget["name"], "description": described(widget.get("description", ""), tag), "view": widget["view"],
            "dimensions": widget["dimensions"], "metrics": widget["metrics"], "filters": widget["filters"],
            "chartType": widget["chartType"], "chartConfig": {**widget.get("chartConfig", {}), "type": widget["chartType"]}}
    return body


def placements_of(widgets, ids):
    """The dashboard's grid: widgets flowed left to right into 12 columns, a row as tall as its tallest tile. A placement's id is
    made from the widget's name, so a second run puts the same placements back."""
    placements, x, y, row = [], 0, 0, 0
    for w in widgets:
        width, height = w.get("layout", {}).get("width", 6), w.get("layout", {}).get("height", 6)
        if x + width > GRID_COLUMNS:
            x, y, row = 0, y + row, 0
        placements.append({"type": "widget", "id": placement_id(w["name"]), "widgetId": ids[w["name"]],
                           "x": x, "y": y, "width": width, "height": height})
        x, row = x + width, max(row, height)
    return placements


def placement_id(widget_name):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", widget_name.lower())).strip("-")[:80]


# ---- comparing what is there with what is wanted ----

def matches(wanted, found):
    """True when every key of `wanted` is in `found` with an equal value (a list is compared item by item): the server may add defaults."""
    if isinstance(wanted, dict):
        return isinstance(found, dict) and all(k in found and matches(v, found[k]) for k, v in wanted.items())
    if isinstance(wanted, list):
        return isinstance(found, list) and len(wanted) == len(found) and all(matches(a, b) for a, b in zip(wanted, found, strict=True))
    if isinstance(wanted, float) or isinstance(found, float):
        return isinstance(found, int | float) and math.isclose(wanted, found, rel_tol=1e-9, abs_tol=1e-15)
    return wanted == found


def widget_current(body, found):
    return matches(body, {k: found.get(k) for k in body})


def model_current(body, found):
    """The model matches when its pattern, unit and every tier (name, priority, conditions, prices) do: the server adds ids."""
    tiers = found.get("pricingTiers") or []
    return (found.get("matchPattern") == body["matchPattern"] and found.get("unit") == body["unit"]
            and matches(body["pricingTiers"], sorted(tiers, key=lambda t: t["priority"])))


def dashboard_current(body, found):
    wanted = {**body, "definition": {"widgets": sorted(body["definition"]["widgets"], key=lambda p: p["id"])}}
    have = {k: found.get(k) for k in body}
    have["definition"] = {"widgets": sorted((found.get("definition") or {}).get("widgets", []), key=lambda p: p["id"])}
    return matches(wanted, have)


# ---- the server ----

def listed(lf, path, limit=PAGE):
    """Every item of a paged list endpoint."""
    page, items = 1, []
    while True:
        response = lf.call("GET", path, params={"page": page, "limit": limit})
        if response.status_code >= 400:
            raise SystemExit(f"GET {path} failed: {lfp._said(response)}")
        body = lfp._body(response)
        items += body.get("data") or []
        if page >= int((body.get("meta") or {}).get("totalPages") or 1):
            return items
        page += 1


def sent(lf, method, path, body, what, say):
    """A write that must work: its JSON, or a SystemExit that says what failed (the body's message, never a key)."""
    response = lf.call(method, path, json=body)
    if response.status_code >= 400:
        raise SystemExit(f"{what} failed: {lfp._said(response)}")
    return lfp._body(response)


def sync_models(lf, models, say, dry_run=False):
    """Create or replace each model under its own id; returns `{created, updated, unchanged, conflicts}`."""
    existing = listed(lf, "/api/public/models", limit=100)
    by_id = {m["id"]: m for m in existing}
    count = {"created": 0, "updated": 0, "unchanged": 0, "conflicts": 0}
    for body in models:
        model_id = MODEL_ID_PREFIX + body["modelName"]
        other = [m["id"] for m in existing if m.get("scope") == "PROJECT" and m["modelName"] == body["modelName"] and m["id"] != model_id]
        if other:
            count["conflicts"] += 1
            say(f"  model        {body['modelName']}: CONFLICT, a project model of that name exists under {other[0]} (not ours): left alone")
            continue
        found = by_id.get(model_id)
        if found and model_current(body, found):
            count["unchanged"] += 1
            say(f"  model        {body['modelName']}: unchanged")
            continue
        verb = "updated" if found else "created"
        count[verb] += 1
        say(f"  model        {body['modelName']}: {'would be ' if dry_run else ''}{verb} ({len(body['pricingTiers'])} tiers)")
        if not dry_run:
            sent(lf, "PUT", f"/api/public/models/{model_id}", body, f"model {body['modelName']}", say)
    return count


def sync_widget(lf, widget, tag, known, say, dry_run=False):
    """Create or update one widget by name; returns `(id, verb)`. A widget of that name without our tag is a conflict (SystemExit)."""
    body = widget_body(widget, tag)
    found = known.get(widget["name"])
    if found is None:
        if dry_run:
            return None, "created"
        made = sent(lf, "POST", "/api/public/unstable/dashboard-widgets", body, f"widget {widget['name']}", say)
        known[widget["name"]] = made
        return made["id"], "created"
    if "[as code:" not in found.get("description", ""):
        raise SystemExit(f"the widget {widget['name']!r} exists and was not made by this script: rename it, or ours")
    if widget_current(body, found):
        return found["id"], "unchanged"
    if not dry_run:
        sent(lf, "PATCH", f"/api/public/unstable/dashboard-widgets/{found['id']}", body, f"widget {widget['name']}", say)
    return found["id"], "updated"


def sync_dashboards(lf, dashboards, say, dry_run=False):
    """Widgets first, then each dashboard with its placements. Returns `{widgets: {created, updated, unchanged}, dashboards: {...}, ids}`."""
    widgets_known = {w["name"]: w for w in listed(lf, "/api/public/unstable/dashboard-widgets")}
    boards_known = {d["name"]: d for d in listed(lf, "/api/public/unstable/dashboards")}
    count = {"widgets": {"created": 0, "updated": 0, "unchanged": 0}, "dashboards": {"created": 0, "updated": 0, "unchanged": 0}, "ids": {}}
    for d in dashboards:
        tag, ids = tag_of(d), {}
        for w in d["widgets"]:
            ids[w["name"]], verb = sync_widget(lf, w, tag, widgets_known, say, dry_run)
            count["widgets"][verb] += 1
        body = {"name": d["name"], "description": described(d.get("description", ""), tag), "filters": d.get("filters", []),
                "definition": {"widgets": placements_of(d["widgets"], {n: i or "(new)" for n, i in ids.items()})}}
        found = boards_known.get(d["name"])
        if found is not None and "[as code:" not in found.get("description", ""):
            raise SystemExit(f"the dashboard {d['name']!r} exists and was not made by this script: rename it, or ours")
        if found is not None and dashboard_current(body, found):
            verb, board = "unchanged", found
        elif dry_run:
            verb, board = ("updated" if found else "created"), found or {}
        elif found is None:
            verb, board = "created", sent(lf, "POST", "/api/public/unstable/dashboards", body, f"dashboard {d['name']}", say)
        else:
            verb, board = "updated", sent(lf, "PATCH", f"/api/public/unstable/dashboards/{found['id']}", body, f"dashboard {d['name']}", say)
        count["dashboards"][verb] += 1
        count["ids"][d["name"]] = board.get("id")
        say(f"  dashboard    {d['name']}: {'would be ' if dry_run and verb != 'unchanged' else ''}{verb}; {len(d['widgets'])} widgets")
    return count


# ---- reading a widget back ----

def widget_query(widget, start, end):
    """The metrics API query the Langfuse UI runs for a widget (read from the v4.94 web bundle): the chart type picks a daily time
    dimension for time series, and for the others a row limit and an order, the pivot's `defaultSort` else the first metric descending
    (the API insists on both for a high-cardinality dimension such as experimentName)."""
    series = widget["chartType"] in TIME_SERIES
    config = widget.get("chartConfig") or {}
    metrics = [{"measure": m["measure"], "aggregation": m["agg"]} for m in (widget["metrics"][:1] if series else widget["metrics"])]
    query = {"view": widget["view"], "dimensions": [{"field": d["field"]} for d in widget["dimensions"]], "metrics": metrics,
             "filters": widget["filters"], "fromTimestamp": start, "toTimestamp": end}
    if series:
        query["timeDimension"] = {"granularity": "day"}
        return query
    first = metrics[0]
    sort = config.get("defaultSort") if widget["chartType"] == "PIVOT_TABLE" else None
    if sort:
        query["orderBy"] = [{"field": sort["column"], "direction": sort["order"].lower()}]
    elif first["aggregation"] != "histogram":
        query["orderBy"] = [{"field": f"{first['aggregation']}_{first['measure']}", "direction": "desc"}]
    cfg = {"row_limit": config.get("row_limit", 100)}
    if widget["chartType"] == "HISTOGRAM":
        cfg["bins"] = config.get("bins", 10)
    query["config"] = cfg
    return query


def verify(lf, dashboards, say, days=30, now=None):
    """Run every widget's query over the last `days`: returns `[(widget name, rows or an error text)]`; says each line."""
    now = now or datetime.now(UTC)
    start, end = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"), now.strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []
    for d in dashboards:
        for w in d["widgets"]:
            response = lf.call("GET", "/api/public/v2/metrics", params={"query": json.dumps(widget_query(w, start, end))})
            if response.status_code >= 400:
                found = f"ERROR {lfp._said(response)}"
            else:
                rows = lfp._body(response).get("data") or []
                found = f"{len(rows)} rows"
                if w["chartType"] in TIME_SERIES:           # a series has a row per day, so say how many days carry a value
                    lit = sum(1 for r in rows if any(isinstance(v, int | float) and v for k, v in r.items() if k != "time_dimension"))
                    found += f", {lit} with data"
            results.append((w["name"], found))
            say(f"  {d['name']} / {w['name']}: {found}")
    return results


# ---- the command ----

def main(argv=None, env=None, client=None, say=print):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="read what is there and say what would change; write nothing")
    p.add_argument("--only", choices=("models", "dashboards"), help="one half (default: both)")
    p.add_argument("--verify", action="store_true", help="after the sync, run each widget's query over --days through the metrics API")
    p.add_argument("--days", type=int, default=30, help="the window --verify queries (default 30)")
    args = p.parse_args(argv)
    models = load_models() if args.only != "dashboards" else []
    dashboards = load_dashboards() if args.only != "models" else []
    try:
        public_key, secret_key, base_url, _ = lfp.settings("dev", env)
    except SystemExit as missing:
        if not args.dry_run:
            raise
        say(f"dry run, no credentials ({missing.code}): {len(models)} models, {len(dashboards)} dashboards, "
            f"{sum(len(d['widgets']) for d in dashboards)} widgets in the files")
        return 0
    lf = lfp.Langfuse(base_url, public_key, secret_key, client)
    say(f"{base_url}" + (" (dry run: nothing is written)" if args.dry_run else ""))
    try:
        if models:
            sync_models(lf, models, say, args.dry_run)
        if dashboards:
            sync_dashboards(lf, dashboards, say, args.dry_run)
        if args.verify:
            bad = [name for name, found in verify(lf, dashboards, say, args.days) if found.startswith("ERROR")]
            if bad:
                say(f"{len(bad)} widget queries failed")
                return 1
    except lfp.Failed as error:
        raise SystemExit(f"Langfuse at {lf.base} could not be reached: {error}") from None
    except SystemExit as stop:
        if stop.code in (None, 0):
            return 0
        print(stop.code, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
