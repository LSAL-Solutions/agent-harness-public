#!/usr/bin/env python3
"""Set up the self-hosted Langfuse's alerts, their GitHub automation and Topics from files in git, by name, idempotently.

Langfuse v4.94 has no public API for alerts (its "monitors"), automations or Topics: the web app's own UI API is the only
way in. This signs in as the owner the way the browser does and calls that API. **It is undocumented and can change in any
release** (see "The procedures" below): every call is checked against the v4.94.0 source, and a run after an upgrade should
start with `--dry-run`.

    scripts/langfuse_ui.py --dry-run alerts      # sign in, read, print what each alert and automation would do; change nothing
    scripts/langfuse_ui.py alerts                # make the automation and the alerts in evals/langfuse/alerts.json
    scripts/langfuse_ui.py connections           # the LLM connections local-super and local-embed (public API, the project keys)
    scripts/langfuse_ui.py topics                # Topics: models, the map "Production agents", automatic processing, its first map
    scripts/langfuse_ui.py all                   # connections, alerts, topics
    scripts/langfuse_ui.py status                # read back all of it
    scripts/langfuse_ui.py queries               # run each alert's query once over its window (public metrics API; read only)

Where it goes and who it is (nothing is read from a file, nothing is printed or written):

    LANGFUSE_UI_BASE_URL  (else LANGFUSE_BASE_URL, else http://127.0.0.1:13000)   the web service: kubectl -n langfuse port-forward
                          svc/langfuse-web 13000:3000, which also skips Cloudflare Access
    LANGFUSE_UI_EMAIL, LANGFUSE_UI_PASSWORD     the owner's login (the password is the k8s secret langfuse/langfuse-init,
                                                key LANGFUSE_INIT_USER_PASSWORD)
    LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY    the project's keys: only for `connections` and `queries`, which use the public API
    GITHUB_DISPATCH_TOKEN                       the token the GitHub automation posts with (`gh auth token`): only when an automation
                                                is made or its URL changes, or with --rotate-github-token. Langfuse stores it encrypted.

What it does, by name (a name is the key: rename one and the old one is left, never deleted; nothing is ever deleted):

    automations  `automations.getAutomations` for the monitor source, then create or update the one in alerts.json. A token is
                 sent only on create, a URL change or --rotate-github-token. An automation whose trigger Langfuse switched off
                 (five failed deliveries in a row) is switched back on and says so.
    alerts       `monitors.all`; each alert of alerts.json is created, or updated when a field differs (filters compared as a
                 set, in Langfuse's own canonical order); a matching one is left untouched, so the schedule is not reset.
    connections  PUT api/public/llm-connections (an upsert by `provider`); the key is a placeholder, vLLM does not check it.
    topics       `topics.saveSetup` (models, idle time, the four built-in facets and the map's filter), `setAutomaticProcessing`,
                 `startRuleSetup` for a new map (or --start-map), then `ruleSetupStatus`.

The procedures (tRPC v11 with superjson at /api/trpc/<router>.<procedure>: a query is GET ?input={"json": ...}, a mutation is
POST {"json": ...}; the session is NextAuth's: GET /api/auth/csrf, then POST /api/auth/callback/credentials, whose Set-Cookie is
sent back by hand because Langfuse names its cookies `__Secure-...` and an http port-forward would otherwise drop them). The
input of each is the zod schema at langfuse/langfuse tag v4.94.0:

    monitors.all {projectId, orderBy: null, page, limit<=100}              web/src/server/api/routers/monitors.ts;
    monitors.create / monitors.update {projectId, [id,] name, view, metric, filters, window, thresholdOperator, alertThreshold,
                 warningThreshold, noData, renotify, tags, triggerIds, status}   packages/shared/src/features/monitors/service/types.ts
    automations.getAutomations {projectId, eventSource}                    web/src/features/automations/server/router.ts
    automations.createAutomation / updateAutomation {projectId, [automationId,] name, eventSource: "monitor", eventAction: [],
                 filter: null, status, actionType, actionConfig}  (createAutomation's reply carries the raw token: dropped here)
    topics.facets, topics.maps, topics.modelSettings, topics.tracingReadinessSettings, topics.currentResults,
    topics.saveSetup, topics.setAutomaticProcessing, topics.setRuleEnabled, topics.startRuleSetup, topics.ruleSetupStatus
                                                                           web/src/features/topics/server/topicsRouter.ts;
                 schemas in packages/shared/src/topics/index.ts

An alert's `triggerIds` are the *trigger* ids of its automations (not the automations'). Filters, the thresholds' order and
the metric's measure are checked by Langfuse on create; a query that cannot run is not (the alert goes ERROR_BAD_QUERY at its
first evaluation), so `queries` runs each one against the metrics API first.
"""

import argparse
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

CONFIG = Path(__file__).resolve().parents[1] / "evals" / "langfuse"
DEFAULT_URL = "http://127.0.0.1:13000"
PLACEHOLDER_KEY = "local-endpoint-no-key"      # an LLM connection needs a non-empty key; vLLM does not check it
OPTION_TYPES = ("stringOptions", "categoryOptions", "arrayOptions")
BUILT_IN_FACETS = ("Intent", "Sentiment", "Outcome", "Issues")
DEFAULT_IDLE_MS = 600_000                      # what Topics uses until a project sets a trace idle time
WINDOW_HOURS = {"5m": 5 / 60, "10m": 10 / 60, "15m": 15 / 60, "30m": 0.5, "1h": 1, "2h": 2, "4h": 4, "1d": 24, "2d": 48, "1w": 168}


class TrpcError(Exception):
    """A UI-API procedure answered with an error."""


def say(line=""):
    print(line, flush=True)


# ---- the session and the calls ----

class Ui:
    """A signed-in session on Langfuse's web service. `secrets` are strings (the password, a token) that no message may carry."""

    def __init__(self, base_url, client=None, secrets=()):
        self.base = base_url.rstrip("/")
        self.http = client or httpx.Client(timeout=httpx.Timeout(60, connect=15), follow_redirects=False)
        self.cookies = {}
        self.secrets = [s for s in secrets if s]
        self.keys = None                                  # (public key, secret key) for the public API

    def clean(self, text):
        text = str(text)
        for secret in self.secrets:
            text = text.replace(secret, "***")
        return text

    def _take(self, response):
        """Keep the cookies a response sets; an expired one is dropped."""
        for header in response.headers.get_list("set-cookie"):
            pair, *attrs = [part.strip() for part in header.split(";")]
            name, _, value = pair.partition("=")
            expired = any(a.lower() == "max-age=0" or a.lower().startswith("expires=thu, 01 jan 1970") for a in attrs)
            if expired or not value:
                self.cookies.pop(name, None)
            else:
                self.cookies[name] = value

    def _send(self, method, path, **more):
        headers = {"cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items())} if self.cookies else {}
        try:
            response = self.http.request(method, f"{self.base}{path}", headers=headers, **more)
        except httpx.TransportError as error:
            raise SystemExit(self.clean(f"{method} {path}: {type(error).__name__}: no answer from {self.base}")) from None
        self._take(response)
        return response

    def login(self, email, password):
        """Sign in with NextAuth's credentials provider and check the session names the user. Returns the user's email."""
        self.secrets.append(password)
        csrf = self._send("GET", "/api/auth/csrf")
        token = (csrf.json() if csrf.status_code == 200 else {}).get("csrfToken")
        if not token:
            raise SystemExit(f"{self.base} gave no CSRF token (GET /api/auth/csrf: {csrf.status_code}): is it Langfuse's web service?")
        done = self._send("POST", "/api/auth/callback/credentials",
                          data={"csrfToken": token, "email": email, "password": password, "callbackUrl": f"{self.base}/",
                                "json": "true"})
        where = ""
        if done.headers.get("content-type", "").startswith("application/json"):
            where = str(done.json().get("url", ""))
        if "error=" in where:
            raise SystemExit(f"Langfuse refused the login for {email}: {where.split('error=')[1].split('&')[0]}")
        session = self._send("GET", "/api/auth/session")
        user = (session.json() if session.status_code == 200 else {}).get("user") or {}
        if not user.get("email"):
            raise SystemExit(f"Langfuse did not start a session for {email} (callback {done.status_code}, session "
                             f"{session.status_code}): check LANGFUSE_UI_EMAIL and LANGFUSE_UI_PASSWORD")
        return user["email"]

    def trpc(self, procedure, payload, *, write=False):
        """One UI-API call; the value of its `result.data.json`. A failed one raises TrpcError without the input."""
        if write:
            response = self._send("POST", f"/api/trpc/{procedure}", json={"json": payload})
        else:
            response = self._send("GET", f"/api/trpc/{procedure}",
                                  params={"input": json.dumps({"json": payload}, separators=(",", ":"))})
        try:
            body = response.json()
        except ValueError:
            raise TrpcError(self.clean(f"{procedure}: HTTP {response.status_code}, not JSON")) from None
        if isinstance(body, list):
            body = body[0] if body else {}
        if "error" in body:
            found = (body["error"] or {}).get("json") or {}
            code = (found.get("data") or {}).get("code") or found.get("code")
            raise TrpcError(self.clean(f"{procedure}: {code}: {found.get('message', 'no message')}"))
        if response.status_code >= 400 or "result" not in body:
            raise TrpcError(self.clean(f"{procedure}: HTTP {response.status_code}"))
        return (body["result"].get("data") or {}).get("json")

    def query(self, procedure, payload):
        return self.trpc(procedure, payload)

    def mutate(self, procedure, payload):
        return self.trpc(procedure, payload, write=True)

    def public(self, method, path, **more):
        """A call on Langfuse's public API with the project's keys."""
        if not self.keys:
            raise SystemExit("set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY: the public API takes the project's keys")
        try:
            response = self.http.request(method, f"{self.base}{path}", auth=self.keys, **more)
        except httpx.TransportError as error:
            raise SystemExit(self.clean(f"{method} {path}: {type(error).__name__}")) from None
        if response.status_code in (401, 403):
            raise SystemExit(f"{method} {path}: {response.status_code}: the project's keys are refused")
        return response


# ---- comparing what is there with what the file says ----

def canonical_filter(item):
    """A filter as Langfuse stores it: a set-valued filter's values sorted."""
    item = {k: v for k, v in item.items() if v is not None}
    if item.get("type") in OPTION_TYPES and isinstance(item.get("value"), list):
        item["value"] = sorted(item["value"])
    return json.dumps(item, sort_keys=True, separators=(",", ":"))


def canonical_filters(items):
    return sorted(canonical_filter(i) for i in items or [])


def same_number(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 1e-9


def monitor_input(project, alert, trigger_ids):
    """The input of monitors.create for an alert of alerts.json (monitors.update takes it too, with the id)."""
    return {"projectId": project, "name": alert["name"], "view": alert["view"], "metric": alert["metric"],
            "filters": alert["filters"], "window": alert["window"], "thresholdOperator": alert["thresholdOperator"],
            "alertThreshold": alert["alertThreshold"], "warningThreshold": alert.get("warningThreshold"),
            "noData": alert.get("noData") or {"mode": "SUBSTITUTE_ZERO"}, "renotify": alert.get("renotify") or {"mode": "OFF"},
            "tags": alert.get("tags") or [], "triggerIds": trigger_ids, "status": alert.get("status", "ACTIVE")}


def monitor_diff(have, want):
    """The fields of an existing alert that differ from the wanted input, by name."""
    out = []
    for key in ("view", "window", "thresholdOperator", "noData", "renotify"):
        if have.get(key) != want[key]:
            out.append(key)
    if (have.get("metric") or {}) != want["metric"]:
        out.append("metric")
    for key in ("alertThreshold", "warningThreshold"):
        if not same_number(have.get(key), want[key]):
            out.append(key)
    if canonical_filters(have.get("filters")) != canonical_filters(want["filters"]):
        out.append("filters")
    if sorted(have.get("tags") or []) != sorted(want["tags"]):
        out.append("tags")
    if sorted(have.get("triggerIds") or []) != sorted(want["triggerIds"]):
        out.append("triggerIds")
    if have.get("status") in ("ACTIVE", "PAUSED") and have["status"] != want["status"]:
        out.append("status")
    return out


def load(name):
    path = CONFIG / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SystemExit(f"{path}: {error}") from None


# ---- the automation and the alerts ----

def ensure_automation(ui, project, want, existing, *, dry, token, rotate):
    """Make or update one GitHub-dispatch automation. Returns `(verb, trigger id or None)`."""
    config = {"type": "GITHUB_DISPATCH", "url": want["url"], "eventType": want["eventType"]}
    base = {"projectId": project, "name": want["name"], "eventSource": "monitor", "eventAction": [], "filter": None,
            "status": "ACTIVE", "actionType": "GITHUB_DISPATCH"}
    if existing is None:
        if dry:
            return "would create" + ("" if token else " (a real run needs GITHUB_DISPATCH_TOKEN)"), None
        if not token:
            raise SystemExit(f"automation {want['name']!r} does not exist: set GITHUB_DISPATCH_TOKEN (`gh auth token`) to make it")
        made = ui.mutate("automations.createAutomation", {**base, "actionConfig": {**config, "githubToken": token}})
        return "created", (made.get("trigger") or {}).get("id")                 # the reply's `webhookSecret` is the token: not kept
    have = (existing.get("action") or {}).get("config") or {}
    trigger = existing.get("trigger") or {}
    why = []
    if (existing.get("action") or {}).get("type") != "GITHUB_DISPATCH":
        why.append("action type")
    if str(have.get("url", "")).rstrip("/") != want["url"].rstrip("/"):
        why.append("url")
    if have.get("eventType") != want["eventType"]:
        why.append("event type")
    if trigger.get("status") != "ACTIVE":
        why.append("trigger was switched off (Langfuse disables it after 5 failed deliveries): switching it on")
    if rotate:
        why.append("new token")
    if not why:
        return "unchanged", trigger.get("id")
    if ("url" in why or rotate or "action type" in why) and not token:
        raise SystemExit(f"automation {want['name']!r} needs a token for this change ({', '.join(why)}): set GITHUB_DISPATCH_TOKEN")
    if dry:
        return "would update (" + ", ".join(why) + ")", trigger.get("id")
    send = {**config, **({"githubToken": token} if token and ("url" in why or rotate or "action type" in why) else {})}
    ui.mutate("automations.updateAutomation", {**base, "automationId": existing["id"], "actionConfig": send})
    return "updated (" + ", ".join(why) + ")", trigger.get("id")


def list_monitors(ui, project):
    found, page = [], 1
    while True:
        got = ui.query("monitors.all", {"projectId": project, "orderBy": None, "page": page, "limit": 100})
        found += got.get("monitors") or []
        if len(found) >= got.get("totalCount", 0) or not got.get("monitors"):
            return found
        page += 1


def apply_alerts(ui, cfg, *, dry, token, rotate, out=say):
    """The automations, then the alerts of alerts.json. Returns the counts by verb."""
    project = cfg["project"]
    counts = {}

    def note(verb, kind, name, detail=""):
        key = verb.split(" (")[0]
        counts[key] = counts.get(key, 0) + 1
        out(f"  {verb:<22} {kind} {name}" + (f"  [{detail}]" if detail else ""))

    autos = ui.query("automations.getAutomations", {"projectId": project, "eventSource": "monitor"})
    by_name = {}
    for automation in autos:
        by_name.setdefault(automation["name"], []).append(automation)
    trigger_of = {}
    for want in cfg["automations"]:
        found = by_name.get(want["name"], [])
        if len(found) > 1:
            raise SystemExit(f"{len(found)} automations are named {want['name']!r}: remove the extra ones in Langfuse first")
        verb, trigger = ensure_automation(ui, project, want, found[0] if found else None, dry=dry, token=token, rotate=rotate)
        trigger_of[want["name"]] = trigger
        note(verb, "automation", want["name"])
    monitors = list_monitors(ui, project)
    by_monitor = {}
    for monitor in monitors:
        by_monitor.setdefault(monitor["name"], []).append(monitor)
    for alert in cfg["alerts"]:
        missing = [n for n in alert.get("automations", []) if n not in trigger_of]
        if missing:
            raise SystemExit(f"alert {alert['name']!r} names automations that are not in the file: {', '.join(missing)}")
        triggers = [trigger_of[n] for n in alert.get("automations", [])]
        if not dry and None in triggers:
            raise SystemExit(f"alert {alert['name']!r}: an automation has no trigger id")
        want = monitor_input(project, alert, [t for t in triggers if t])
        found = by_monitor.get(alert["name"], [])
        if len(found) > 1:
            raise SystemExit(f"{len(found)} alerts are named {alert['name']!r}: remove the extra ones in Langfuse first")
        if not found:
            if not dry:
                ui.mutate("monitors.create", want)
            note("would create" if dry else "created", "alert", alert["name"], f"{alert['window']}, {alert['status']}")
            continue
        have = found[0]
        # a dry run before the automation exists has no trigger id to compare: that field is not a difference
        compared = want if None not in triggers else {**want, "triggerIds": have.get("triggerIds") or []}
        diff = monitor_diff(have, compared)
        if have.get("status") == "ERROR_BAD_QUERY":
            out(f"  WARNING                alert {alert['name']}: Langfuse marked its query bad (ERROR_BAD_QUERY): run `queries`")
        if not diff:
            note("unchanged", "alert", alert["name"], f"{have.get('severity', '?')}")
            continue
        if not dry:
            ui.mutate("monitors.update", {**want, "id": have["id"]})
        note("would update" if dry else "updated", "alert", alert["name"], ", ".join(diff))
    wanted = {a["name"] for a in cfg["alerts"]}
    for name in sorted(set(by_monitor) - wanted):
        out(f"  left alone             alert {name}  [not in {CONFIG.name}/alerts.json]")
    return counts


# ---- the LLM connections (public API) ----

def apply_connections(ui, cfg, *, dry, out=say):
    counts = {}
    listed, page = [], 1
    while True:
        got = ui.public("GET", "/api/public/llm-connections", params={"page": page, "limit": 100}).json()
        listed += got.get("data") or []
        if page >= (got.get("meta") or {}).get("totalPages", 1):
            break
        page += 1
    by_provider = {c["provider"]: c for c in listed}
    for want in cfg["connections"]:
        have = by_provider.get(want["provider"])
        body = {"provider": want["provider"], "adapter": want["adapter"], "secretKey": PLACEHOLDER_KEY, "baseURL": want["baseURL"],
                "customModels": want["customModels"], "withDefaultModels": want["withDefaultModels"], "config": want["config"]}
        diff = []
        if have is None:
            verb = "would create" if dry else "created"
        else:
            for key, mine in (("adapter", want["adapter"]), ("baseURL", want["baseURL"]),
                              ("withDefaultModels", want["withDefaultModels"]), ("config", want["config"])):
                if have.get(key) != mine:
                    diff.append(key)
            if sorted(have.get("customModels") or []) != sorted(want["customModels"]):
                diff.append("customModels")
            verb = "unchanged" if not diff else ("would update" if dry else "updated")
        if verb in ("created", "updated"):
            reply = ui.public("PUT", "/api/public/llm-connections", json=body)
            if reply.status_code >= 400:
                raise SystemExit(ui.clean(f"PUT llm-connections {want['provider']}: {reply.status_code} {reply.text[:300]}"))
        counts[verb] = counts.get(verb, 0) + 1
        out(f"  {verb:<22} connection {want['provider']}  [{want['adapter']} {want['baseURL']} {', '.join(want['customModels'])}]"
            + (f"  ({', '.join(diff)})" if diff else ""))
    return counts


# ---- Topics ----

def facet_names(facets, ids):
    by_id = {f["id"]: f for f in facets}
    return [by_id[i]["name"] for i in ids if i in by_id]


def apply_topics(ui, cfg, *, dry, start_map, out=say):
    """Topics' models, the map, automatic processing and its first map. Returns what it did, by name."""
    project, want = cfg["project"], cfg["topics"]
    unknown = [n for n in want["facets"] if n not in BUILT_IN_FACETS]
    if unknown:
        raise SystemExit(f"topics.json: {', '.join(unknown)} is not a built-in facet ({', '.join(BUILT_IN_FACETS)})")
    facets = ui.query("topics.facets", {"projectId": project}) or []
    rules = (ui.query("topics.maps", {"projectId": project}) or {}).get("rules") or []
    settings = ui.query("topics.modelSettings", {"projectId": project}) or {}
    idle = (ui.query("topics.tracingReadinessSettings", {"projectId": project}) or {}).get("traceIdleMs")
    same_name = [r for r in rules if r.get("name") == want["map"]]
    if len(same_name) > 1:
        raise SystemExit(f"{len(same_name)} maps are named {want['map']!r}: remove the extra ones in Langfuse first")
    rule = same_name[0] if same_name else None
    done = []

    differs = []
    for slot in ("summary", "embedding", "clustering"):
        if settings.get(slot) != want[slot]:
            differs.append(slot)
    if settings.get("embeddingDimensions") != want["embeddingDimensions"]:
        differs.append("embeddingDimensions")
    if (idle if idle is not None else DEFAULT_IDLE_MS) != want["traceIdleMs"]:
        differs.append("traceIdleMs")
    if rule is None:
        differs.append("the map does not exist")
    else:
        if sorted(facet_names(facets, rule.get("facetIds") or [])) != sorted(want["facets"]):
            differs.append("facets")
        if canonical_filters(rule.get("filter")) != canonical_filters(want["filter"]):
            differs.append("filter")
    created = rule is None
    if differs:
        out(f"  {'would save' if dry else 'saving':<22} setup  [{', '.join(differs)}]")
        if not dry:
            builtin = {f["id"] for f in facets if f.get("isBuiltIn")}
            body = {"projectId": project, "summary": want["summary"], "embedding": want["embedding"],
                    "embeddingDimensions": want["embeddingDimensions"], "clustering": want["clustering"],
                    "traceIdleMs": want["traceIdleMs"], "facets": [{"name": n, "enabled": n in want["facets"]} for n in BUILT_IN_FACETS],
                    "filter": want["filter"]}
            if rule is None:
                body["name"] = want["map"]
            else:
                body["ruleId"] = rule["id"]
                custom = [i for i in rule.get("facetIds") or [] if i not in builtin]
                if custom:
                    body["customFacetIds"] = custom
            rule = ui.mutate("topics.saveSetup", body)
            done.append("saved")
    else:
        out(f"  {'unchanged':<22} setup  [models, facets and filter match]")
    if dry and rule is None:
        out(f"  {'would turn on':<22} automatic processing, then start the first map")
        return done
    current = rule or {}
    enabled_wanted = settings.get("enabled") is True and current.get("enabled") is not False
    if not enabled_wanted or current.get("sampling") != want["sampling"]:
        out(f"  {'would turn on' if dry else 'turning on':<22} automatic processing  [sampling {want['sampling']}]")
        if not dry:
            ui.mutate("topics.setAutomaticProcessing", {"projectId": project, "enabled": True, "ruleId": rule["id"],
                                                         "sampling": want["sampling"]})
            if current.get("enabled") is False:
                ui.mutate("topics.setRuleEnabled", {"projectId": project, "id": rule["id"], "enabled": True})
            done.append("automatic processing on")
    else:
        out(f"  {'unchanged':<22} automatic processing  [on, sampling {current.get('sampling')}]")
    status = ui.query("topics.ruleSetupStatus", {"projectId": project, "ruleId": rule["id"]})
    active = bool(status) and status.get("phase") not in ("done", "failed")
    if (created or start_map) and not active:
        out(f"  {'would start' if dry else 'starting':<22} the first map")
        if not dry:
            ui.mutate("topics.startRuleSetup", {"projectId": project, "ruleId": rule["id"]})
            done.append("map started")
            status = ui.query("topics.ruleSetupStatus", {"projectId": project, "ruleId": rule["id"]})
    if status:
        out(f"  map setup              phase {status.get('phase')}, {status.get('seededCount', 0)} traces seeded"
            + (f", error: {status['error']}" if status.get("error") else ""))
    return done


# ---- reading it back ----

def show_status(ui, alerts_cfg, topics_cfg, out=say):
    project = alerts_cfg["project"]
    out("Automations")
    for a in ui.query("automations.getAutomations", {"projectId": project, "eventSource": "monitor"}):
        config = (a.get("action") or {}).get("config") or {}
        out(f"  {a['name']}: {a['action'].get('type')} {config.get('url')} event {config.get('eventType')}, token "
            f"{config.get('displayGitHubToken')}, trigger {(a.get('trigger') or {}).get('status')}")
    out("Alerts")
    for m in sorted(list_monitors(ui, project), key=lambda m: m["name"]):
        out(f"  {m['name']}: {m.get('status')} {m.get('severity')} {m.get('window')} {m.get('thresholdOperator')} "
            f"warn {m.get('warningThreshold')} alert {m.get('alertThreshold')}, last alerted {m.get('alertedAt')}")
    out("Topics")
    settings = ui.query("topics.modelSettings", {"projectId": project}) or {}
    out(f"  models: summary {settings.get('summary')}, embedding {settings.get('embedding')} ({settings.get('embeddingDimensions')}), "
        f"clustering {settings.get('clustering')}; automatic processing {settings.get('enabled')}"
        + (f"; BLOCKED {settings.get('blockReason')}: {settings.get('blockMessage')}" if settings.get("blockReason") else ""))
    for rule in (ui.query("topics.maps", {"projectId": project}) or {}).get("rules") or []:
        setup = ui.query("topics.ruleSetupStatus", {"projectId": project, "ruleId": rule["id"]}) or {}
        out(f"  map {rule['name']}: enabled {rule.get('enabled')}, sampling {rule.get('sampling')}, last refit {rule.get('lastRefitAt')}, "
            f"setup {setup.get('phase', 'none')} ({setup.get('seededCount', 0)} seeded)")
    results = ui.query("topics.currentResults", {"projectId": project}) or {}
    out(f"  stored summaries: {results.get('hasStoredSummaries')}; facets with a map: {len(results.get('facets') or [])}")


def alert_window(alert):
    return WINDOW_HOURS[alert["window"]]


def run_queries(ui, cfg, out=say):
    """Each alert's query, once, over its own window, against the public metrics API: a 400 here is an alert that would
    go ERROR_BAD_QUERY. Read only. Prints the value (the alerts' filters never match nothing by accident: 'no data' is real)."""
    now = datetime.now(UTC)
    failed = 0
    for alert in cfg["alerts"]:
        query = {"view": alert["view"], "dimensions": [], "metrics": [alert["metric"]], "filters": alert["filters"],
                 "fromTimestamp": (now - timedelta(hours=alert_window(alert))).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "toTimestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "timeDimension": None}
        reply = ui.public("GET", "/api/public/v2/metrics", params={"query": json.dumps(query)})
        if reply.status_code != 200:
            failed += 1
            out(f"  FAILS   {alert['name']}: {reply.status_code} {reply.text[:200]}")
            continue
        rows = reply.json().get("data") or []
        value = rows[0].get(f"{alert['metric']['aggregation']}_{alert['metric']['measure']}") if rows else None
        out(f"  runs    {alert['name']}: {'no data' if value is None else value}")
    return failed


# ---- the command line ----

def main(argv=None, environ=None, client=None, out=say):
    environ = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(description="Alerts, their GitHub automation and Topics in the self-hosted Langfuse.")
    parser.add_argument("command", choices=["alerts", "connections", "topics", "all", "status", "queries"])
    parser.add_argument("--dry-run", action="store_true", help="sign in and read, print what would change, change nothing")
    parser.add_argument("--rotate-github-token", action="store_true", help="send GITHUB_DISPATCH_TOKEN to the existing automation too")
    parser.add_argument("--start-map", action="store_true", help="start the Topics map's setup again (a new map starts by itself)")
    args = parser.parse_args(argv)
    base = environ.get("LANGFUSE_UI_BASE_URL") or environ.get("LANGFUSE_BASE_URL") or DEFAULT_URL
    token = environ.get("GITHUB_DISPATCH_TOKEN")
    ui = Ui(base, client=client, secrets=[token, environ.get("LANGFUSE_SECRET_KEY")])
    if environ.get("LANGFUSE_PUBLIC_KEY") and environ.get("LANGFUSE_SECRET_KEY"):
        ui.keys = (environ["LANGFUSE_PUBLIC_KEY"], environ["LANGFUSE_SECRET_KEY"])
    needs_login = args.command not in ("connections", "queries")
    if needs_login:
        email, password = environ.get("LANGFUSE_UI_EMAIL"), environ.get("LANGFUSE_UI_PASSWORD")
        if not email or not password:
            raise SystemExit("set LANGFUSE_UI_EMAIL and LANGFUSE_UI_PASSWORD: the UI API takes the owner's login")
        out(f"signed in as {ui.login(email, password)} at {ui.base}" + ("  (dry run: nothing is changed)" if args.dry_run else ""))
    alerts_cfg, topics_cfg = load("alerts.json"), load("topics.json")
    failed = 0
    if args.command in ("connections", "all"):
        out("LLM connections")
        apply_connections(ui, topics_cfg, dry=args.dry_run, out=out)
    if args.command in ("alerts", "all"):
        out("Automations and alerts")
        apply_alerts(ui, alerts_cfg, dry=args.dry_run, token=token, rotate=args.rotate_github_token, out=out)
    if args.command in ("topics", "all"):
        out("Topics")
        apply_topics(ui, topics_cfg, dry=args.dry_run, start_map=args.start_map, out=out)
    if args.command == "status":
        show_status(ui, alerts_cfg, topics_cfg, out=out)
    if args.command == "queries":
        out("Alert queries")
        failed = run_queries(ui, alerts_cfg, out=out)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TrpcError as error:
        raise SystemExit(f"Langfuse refused: {error}") from None
