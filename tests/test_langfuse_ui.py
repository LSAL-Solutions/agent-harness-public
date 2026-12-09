"""scripts/langfuse_ui.py against a fake Langfuse (httpx.MockTransport): the NextAuth sign-in, the UI-API calls it makes for
automations, alerts and Topics, that a second run changes nothing, the dry run, that a token is sent only when it must be
and never printed, and that the files in evals/langfuse/ are what Langfuse's own schemas accept. No network, no Langfuse."""

import base64
import copy
import json
import re
from urllib.parse import parse_qs, unquote

import httpx
import pytest

from evals_support import ROOT, load

ui = load("scripts/langfuse_ui.py", "langfuse_ui")
EMAIL, PASSWORD, TOKEN = "owner@example.test", "pw-very-secret", "ghp_thisisthetoken"
PK, SK = "pk-lf-test", "sk-lf-test"
ENV = {"LANGFUSE_UI_BASE_URL": "https://lf.test", "LANGFUSE_UI_EMAIL": EMAIL, "LANGFUSE_UI_PASSWORD": PASSWORD,
       "GITHUB_DISPATCH_TOKEN": TOKEN, "LANGFUSE_PUBLIC_KEY": PK, "LANGFUSE_SECRET_KEY": SK}
SECRETS = (PASSWORD, TOKEN, SK)
CSRF_COOKIE, SESSION_COOKIE = "__Secure-next-auth.csrf-token", "__Secure-next-auth.session-token"


def trpc_ok(value):
    return httpx.Response(200, json={"result": {"data": {"json": value}}})


def trpc_fail(code, message, status=400):
    return httpx.Response(status, json={"error": {"json": {"message": message, "code": -32600, "data": {"code": code}}}})


def canon(filters):
    """Langfuse stores an alert's filters sorted, and a set-valued filter's values sorted."""
    return [json.loads(f) for f in ui.canonical_filters(filters)]


class Langfuse:
    """A fake Langfuse: NextAuth's credentials sign-in with its cookies, the tRPC procedures the script calls, and the public
    API's LLM connections and metrics. Keeps its state, as the real one does, and records every mutation."""

    def __init__(self, *, with_session_cookie_flags=True):
        self.requests, self.mutations = [], []
        self.automations, self.monitors, self.connections = [], [], {}
        self.rules, self.facets, self.settings, self.idle = [], [], {"summary": None, "embedding": None, "embeddingDimensions": 1024,
                                                                      "clustering": None, "enabled": None}, None
        self.setups, self.metrics_status, self.counter = {}, 200, 0

    def new_id(self, prefix):
        self.counter += 1
        return f"{prefix}{self.counter}"

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler), follow_redirects=False)

    # -- the handler --
    def handler(self, request):
        self.requests.append(request)
        path = request.url.path
        cookies = dict(c.strip().split("=", 1) for c in request.headers.get("cookie", "").split(";") if "=" in c)
        if path == "/api/auth/csrf":
            return httpx.Response(200, json={"csrfToken": "csrf-1"},
                                  headers={"set-cookie": f"{CSRF_COOKIE}=csrf-1%7Chash; Path=/; HttpOnly; Secure; SameSite=Lax"})
        if path == "/api/auth/callback/credentials":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if form.get("csrfToken") != "csrf-1" or not cookies.get(CSRF_COOKIE, "").startswith("csrf-1"):
                return httpx.Response(200, json={"url": "https://lf.test/auth/sign-in?error=MissingCSRF"})
            if form.get("email") != EMAIL or form.get("password") != PASSWORD:
                return httpx.Response(200, json={"url": "https://lf.test/auth/sign-in?error=CredentialsSignin&code=credentials"})
            return httpx.Response(200, json={"url": "https://lf.test/"},
                                  headers={"set-cookie": f"{SESSION_COOKIE}=jwt-1; Path=/; HttpOnly; Secure"})
        if path == "/api/auth/session":
            return httpx.Response(200, json={"user": {"email": EMAIL}} if cookies.get(SESSION_COOKIE) == "jwt-1" else {})
        if path.startswith("/api/trpc/"):
            if cookies.get(SESSION_COOKIE) != "jwt-1":
                return trpc_fail("UNAUTHORIZED", "You must be signed in", 401)
            procedure = path.removeprefix("/api/trpc/")
            if request.method == "GET":
                payload = json.loads(unquote(request.url.params["input"]))["json"]
            else:
                payload = json.loads(request.content)["json"]
                self.mutations.append((procedure, copy.deepcopy(payload)))
            handler = getattr(self, "p_" + procedure.replace(".", "_"), None)
            return handler(payload) if handler else trpc_fail("NOT_FOUND", f"No procedure {procedure}", 404)
        if path.startswith("/api/public/"):
            user, _, secret = base64.b64decode(request.headers.get("authorization", "Basic ")[6:]).decode().partition(":")
            if (user, secret) != (PK, SK):
                return httpx.Response(401, json={"message": "Invalid credentials"})
            if request.method == "PUT":
                self.mutations.append(("PUT " + path, json.loads(request.content)))
            return self.public(request, path)
        return httpx.Response(404)

    # -- automations --
    def p_automations_getAutomations(self, p):
        assert p["eventSource"] == "monitor"
        return trpc_ok(copy.deepcopy(self.automations))

    def action_config(self, c, old=None):
        token = c.get("githubToken")
        keep = (old or {}).get("displayGitHubToken")
        return {"type": "GITHUB_DISPATCH", "url": c["url"], "eventType": c["eventType"],
                "displayGitHubToken": (token[:4] + "..." + token[-1]) if token else keep}

    def p_automations_createAutomation(self, p):
        assert p["eventSource"] == "monitor" and p["eventAction"] == [] and p["filter"] is None
        token = p["actionConfig"].get("githubToken")
        assert token, "a new GitHub automation needs its token"
        automation = {"id": self.new_id("auto"), "name": p["name"],
                      "trigger": {"id": self.new_id("trig"), "eventSource": "monitor", "status": p["status"]},
                      "action": {"id": self.new_id("act"), "type": p["actionType"], "config": self.action_config(p["actionConfig"])}}
        self.automations.append(automation)
        return trpc_ok({"action": automation["action"], "trigger": automation["trigger"], "automation": {"id": automation["id"]},
                        "webhookSecret": token})

    def p_automations_updateAutomation(self, p):
        found = next(a for a in self.automations if a["id"] == p["automationId"])
        if p["actionConfig"]["url"].rstrip("/") != found["action"]["config"]["url"].rstrip("/") and not p["actionConfig"].get("githubToken"):
            return trpc_fail("BAD_REQUEST", "GitHub Personal Access Token is required when changing the dispatch URL")
        found["name"], found["trigger"]["status"] = p["name"], p["status"]
        found["action"]["config"] = self.action_config(p["actionConfig"], found["action"]["config"])
        return trpc_ok({"trigger": found["trigger"]})

    # -- alerts --
    def p_monitors_all(self, p):
        assert p["orderBy"] is None and p["limit"] <= 100
        page = self.monitors[(p["page"] - 1) * p["limit"]:p["page"] * p["limit"]]
        return trpc_ok({"monitors": copy.deepcopy(page), "totalCount": len(self.monitors)})

    def store(self, p, monitor_id):
        if p["warningThreshold"] is not None and p["thresholdOperator"] in ("GT", "GTE"):
            assert p["warningThreshold"] < p["alertThreshold"], "alertThreshold must be > warningThreshold"
        row = {k: copy.deepcopy(v) for k, v in p.items() if k != "projectId"}
        row.update(id=monitor_id, filters=canon(p["filters"]), severity="UNKNOWN", alertedAt=None)
        return row

    def p_monitors_create(self, p):
        assert p["triggerIds"], "At least one automation is required"
        row = self.store(p, self.new_id("mon"))
        self.monitors.append(row)
        return trpc_ok(row)

    def p_monitors_update(self, p):
        index = next(i for i, m in enumerate(self.monitors) if m["id"] == p["id"])
        self.monitors[index] = self.store(p, p["id"])
        return trpc_ok(self.monitors[index])

    # -- Topics --
    def p_topics_facets(self, p):
        return trpc_ok(self.facets)

    def p_topics_maps(self, p):
        return trpc_ok({"rules": copy.deepcopy(self.rules), "analyses": []})

    def p_topics_modelSettings(self, p):
        return trpc_ok(self.settings)

    def p_topics_tracingReadinessSettings(self, p):
        return trpc_ok({"traceIdleMs": self.idle})

    def p_topics_saveSetup(self, p):
        assert [f["name"] for f in p["facets"]] == list(ui.BUILT_IN_FACETS)
        if not self.facets:
            self.facets = [{"id": self.new_id("facet"), "name": n, "isBuiltIn": True} for n in ui.BUILT_IN_FACETS]
        ids = [f["id"] for f in self.facets if any(x["name"] == f["name"] and x["enabled"] for x in p["facets"])]
        self.settings.update({k: p[k] for k in ("summary", "embedding", "embeddingDimensions", "clustering")})
        self.idle = p["traceIdleMs"]
        if p.get("ruleId"):
            rule = next(r for r in self.rules if r["id"] == p["ruleId"])
            rule.update(filter=p["filter"], facetIds=ids)
        else:
            rule = {"id": self.new_id("rule"), "name": p["name"], "filter": p["filter"], "facetIds": ids, "sampling": 1, "enabled": True,
                    "lastRefitAt": None}
            self.rules.append(rule)
        return trpc_ok(rule)

    def p_topics_setAutomaticProcessing(self, p):
        self.settings["enabled"] = p["enabled"]
        next(r for r in self.rules if r["id"] == p["ruleId"])["sampling"] = p["sampling"]
        return trpc_ok({"enabled": p["enabled"], "sampling": p["sampling"]})

    def p_topics_setRuleEnabled(self, p):
        next(r for r in self.rules if r["id"] == p["id"])["enabled"] = p["enabled"]
        return trpc_ok({})

    def p_topics_startRuleSetup(self, p):
        self.setups[p["ruleId"]] = {"phase": "selecting", "seededCount": 0, "error": None}
        return trpc_ok(self.setups[p["ruleId"]])

    def p_topics_ruleSetupStatus(self, p):
        return trpc_ok(self.setups.get(p["ruleId"]))

    def p_topics_currentResults(self, p):
        return trpc_ok({"hasStoredSummaries": False, "facets": []})

    # -- the public API --
    def public(self, request, path):
        if path == "/api/public/llm-connections" and request.method == "GET":
            return httpx.Response(200, json={"data": list(self.connections.values()), "meta": {"page": 1, "totalPages": 1}})
        if path == "/api/public/llm-connections" and request.method == "PUT":
            b = json.loads(request.content)
            assert b["secretKey"] and b["adapter"] == "openai"
            self.connections[b["provider"]] = {"id": "c-" + b["provider"], **{k: v for k, v in b.items() if k != "secretKey"},
                                               "displaySecretKey": "****"}
            return httpx.Response(200, json=self.connections[b["provider"]])
        if path == "/api/public/v2/metrics":
            if self.metrics_status != 200:
                return httpx.Response(self.metrics_status, json={"message": "Invalid filter column"})
            query = json.loads(request.url.params["query"])
            metric = query["metrics"][0]
            return httpx.Response(200, json={"data": [{f"{metric['aggregation']}_{metric['measure']}": 4.5}]})
        return httpx.Response(404)


def run(server, *argv, env=None, lines=None):
    """main() against the fake, returning (status, output lines)."""
    lines = [] if lines is None else lines
    status = ui.main(list(argv), environ={**ENV, **(env or {})}, client=server.client(), out=lines.append)
    return status, lines


def text(lines):
    return "\n".join(lines)


def no_secrets(server, lines):
    """Nothing the script printed, and no request line or URL it made, carries a secret."""
    out = text(lines)
    assert not any(s in out for s in SECRETS)
    assert not any(s in str(r.url) for r in server.requests for s in SECRETS)


# ---- the sign-in ----

def test_login_sends_the_csrf_cookie_back_and_keeps_the_session_cookie():
    server = Langfuse()
    session = ui.Ui("https://lf.test", client=server.client())
    assert session.login(EMAIL, PASSWORD) == EMAIL
    callback = next(r for r in server.requests if r.url.path == "/api/auth/callback/credentials")
    assert callback.headers["cookie"] == f"{CSRF_COOKIE}=csrf-1%7Chash"
    assert session.cookies[SESSION_COOKIE] == "jwt-1"
    assert session.query("automations.getAutomations", {"projectId": "p", "eventSource": "monitor"}) == []


def test_a_refused_login_says_why_and_not_the_password():
    server = Langfuse()
    session = ui.Ui("https://lf.test", client=server.client())
    with pytest.raises(SystemExit) as refused:
        session.login(EMAIL, "wrong-password")
    assert "CredentialsSignin" in str(refused.value) and "wrong-password" not in str(refused.value)


def test_a_procedure_without_a_session_is_refused_and_the_error_has_no_input():
    session = ui.Ui("https://lf.test", client=Langfuse().client(), secrets=[TOKEN])
    with pytest.raises(ui.TrpcError, match="UNAUTHORIZED"):
        session.query("monitors.all", {"projectId": "p", "orderBy": None, "page": 1, "limit": 100})


def test_secrets_are_scrubbed_from_an_error():
    server = Langfuse()
    server.p_automations_getAutomations = lambda p: trpc_fail("BAD_REQUEST", f"rejected {TOKEN}")
    session = ui.Ui("https://lf.test", client=server.client(), secrets=[TOKEN])
    session.login(EMAIL, PASSWORD)
    with pytest.raises(ui.TrpcError) as error:
        session.query("automations.getAutomations", {"projectId": "p", "eventSource": "monitor"})
    assert TOKEN not in str(error.value) and "***" in str(error.value)


# ---- the automation and the alerts ----

def test_first_run_makes_the_automation_with_the_token_and_every_alert_once():
    server, alerts = Langfuse(), ui.load("alerts.json")
    status, lines = run(server, "alerts")
    assert status == 0
    created = [(p, m) for p, m in server.mutations if p == "automations.createAutomation"]
    assert len(created) == 1
    body = created[0][1]
    assert body["name"] == "github-issues" and body["actionType"] == "GITHUB_DISPATCH" and body["eventSource"] == "monitor"
    assert body["actionConfig"] == {"type": "GITHUB_DISPATCH", "url": "https://api.github.com/repos/LSAL-Solutions/agent-harness/dispatches",
                                    "eventType": "langfuse-alert", "githubToken": TOKEN}
    assert [m["name"] for m in server.monitors] == [a["name"] for a in alerts["alerts"]]
    trigger = server.automations[0]["trigger"]["id"]
    assert all(m["triggerIds"] == [trigger] for m in server.monitors)
    paused = [m for m in server.monitors if m["status"] == "PAUSED"]
    assert [m["name"] for m in paused] == ["quantlay-desk: groundedness below baseline"]
    no_secrets(server, lines)


def test_a_second_run_changes_nothing_and_sends_no_token():
    server = Langfuse()
    run(server, "alerts")
    before = copy.deepcopy(server.monitors)
    server.mutations.clear()
    status, lines = run(server, "alerts", env={"GITHUB_DISPATCH_TOKEN": ""})
    assert status == 0 and server.mutations == [] and server.monitors == before
    assert "created" not in text(lines) and text(lines).count("unchanged") == 1 + len(before)
    no_secrets(server, lines)


def test_a_changed_threshold_updates_that_alert_and_no_other():
    server = Langfuse()
    run(server, "alerts")
    server.mutations.clear()
    config = ui.load("alerts.json")
    config["alerts"][0]["alertThreshold"] = 20000
    config["alerts"][1]["filters"] = list(reversed(config["alerts"][1]["filters"]))        # the same set, in another order
    lines = []
    session = ui.Ui("https://lf.test", client=server.client())
    session.login(EMAIL, PASSWORD)
    ui.apply_alerts(session, config, dry=False, token=None, rotate=False, out=lines.append)
    assert [(p, m["name"], m["alertThreshold"]) for p, m in server.mutations] == [("monitors.update", config["alerts"][0]["name"], 20000)]
    assert re.search(r"updated\s+alert resume-ask: p95 latency\s+\[alertThreshold\]", text(lines))


def test_dry_run_reads_and_prints_but_changes_nothing():
    server = Langfuse()
    status, lines = run(server, "--dry-run", "alerts")
    assert status == 0 and server.mutations == [] and server.automations == [] and server.monitors == []
    out = text(lines)
    assert "would create" in out and "automation github-issues" in out and out.count("would create") == 1 + len(ui.load("alerts.json")["alerts"])
    no_secrets(server, lines)


def test_dry_run_on_a_live_setup_names_the_field_that_differs():
    server = Langfuse()
    run(server, "alerts")
    server.monitors[2]["renotify"] = {"mode": "OFF"}
    server.mutations.clear()
    status, lines = run(server, "--dry-run", "alerts")
    assert status == 0 and server.mutations == []
    assert re.search(r"would update\s+alert resume-ask: failed runs\s+\[renotify\]", text(lines))


def test_a_new_automation_without_a_token_stops_before_changing_anything():
    server = Langfuse()
    with pytest.raises(SystemExit, match="GITHUB_DISPATCH_TOKEN"):
        run(server, "alerts", env={"GITHUB_DISPATCH_TOKEN": ""})
    assert server.mutations == []


def test_a_dry_run_needs_no_token_but_says_a_real_run_does():
    server = Langfuse()
    status, lines = run(server, "--dry-run", "alerts", env={"GITHUB_DISPATCH_TOKEN": ""})
    assert status == 0 and server.mutations == [] and "a real run needs GITHUB_DISPATCH_TOKEN" in text(lines)


def test_a_trigger_langfuse_switched_off_is_switched_on_without_the_token():
    server = Langfuse()
    run(server, "alerts")
    server.automations[0]["trigger"]["status"] = "INACTIVE"
    server.mutations.clear()
    status, lines = run(server, "alerts", env={"GITHUB_DISPATCH_TOKEN": ""})
    assert status == 0
    assert [p for p, _ in server.mutations] == ["automations.updateAutomation"]
    assert "githubToken" not in server.mutations[0][1]["actionConfig"] and server.mutations[0][1]["status"] == "ACTIVE"
    assert "switching it on" in text(lines) and server.automations[0]["trigger"]["status"] == "ACTIVE"


def test_the_token_is_not_sent_again_when_only_the_trigger_needs_switching_on():
    server = Langfuse()
    run(server, "alerts")
    server.automations[0]["trigger"]["status"] = "INACTIVE"
    server.mutations.clear()
    status, lines = run(server, "alerts")                                  # the token is in the environment this time
    assert status == 0 and [p for p, _ in server.mutations] == ["automations.updateAutomation"]
    assert "githubToken" not in server.mutations[0][1]["actionConfig"]
    no_secrets(server, lines)


def test_a_new_url_needs_the_token_and_rotate_sends_it():
    server = Langfuse()
    run(server, "alerts")
    server.automations[0]["action"]["config"]["url"] = "https://api.github.com/repos/someone/else/dispatches"
    with pytest.raises(SystemExit, match="needs a token"):
        run(server, "alerts", env={"GITHUB_DISPATCH_TOKEN": ""})
    server.mutations.clear()
    run(server, "alerts")
    assert server.mutations[0][1]["actionConfig"]["githubToken"] == TOKEN
    server.mutations.clear()
    run(server, "alerts")
    assert server.mutations == []
    status, lines = run(server, "--rotate-github-token", "alerts")
    assert status == 0 and server.mutations[0][1]["actionConfig"]["githubToken"] == TOKEN
    no_secrets(server, lines)


def test_alerts_not_in_the_file_are_left_alone_and_named():
    server = Langfuse()
    run(server, "alerts")
    server.monitors.append({"id": "mon-x", "name": "someone else's alert", "status": "ACTIVE", "severity": "OK", "triggerIds": ["t"]})
    server.mutations.clear()
    status, lines = run(server, "alerts")
    assert status == 0 and server.mutations == [] and "left alone" in text(lines) and "someone else's alert" in text(lines)


def test_two_alerts_of_one_name_stop_it():
    server = Langfuse()
    run(server, "alerts")
    server.monitors.append(dict(server.monitors[0], id="mon-dup"))
    with pytest.raises(SystemExit, match="remove the extra ones"):
        run(server, "alerts")


def test_a_bad_query_is_warned_about():
    server = Langfuse()
    run(server, "alerts")
    server.monitors[0]["status"] = "ERROR_BAD_QUERY"
    _, lines = run(server, "alerts")
    assert "ERROR_BAD_QUERY" in text(lines)


def test_more_than_a_page_of_alerts_is_read_in_full():
    server = Langfuse()
    run(server, "alerts")
    server.monitors += [{"id": f"x{i}", "name": f"other {i}", "status": "ACTIVE", "triggerIds": ["t"]} for i in range(120)]
    server.mutations.clear()
    status, lines = run(server, "alerts")
    assert status == 0 and server.mutations == [] and text(lines).count("left alone") == 120


# ---- the LLM connections ----

def test_connections_are_made_once_and_a_changed_url_updates_one():
    server = Langfuse()
    status, lines = run(server, "connections")
    assert status == 0 and sorted(server.connections) == ["local-embed", "local-super"]
    put = dict(server.mutations)["PUT /api/public/llm-connections"]
    assert put["baseURL"].startswith("http://vllm-embed.llm.internal:8604") and put["withDefaultModels"] is False
    assert put["customModels"] == ["nemotron-3-embed-1b"] and put["config"] == {"useResponsesApi": False}
    server.mutations.clear()
    run(server, "connections")
    assert server.mutations == []
    server.connections["local-super"]["baseURL"] = "http://elsewhere.test/v1"
    run(server, "connections")
    assert [m["provider"] for _, m in server.mutations] == ["local-super"]
    no_secrets(server, lines)


def test_connections_dry_run_puts_nothing():
    server = Langfuse()
    status, lines = run(server, "--dry-run", "connections")
    assert status == 0 and server.mutations == [] and text(lines).count("would create") == 2


def test_connections_need_the_project_keys():
    with pytest.raises(SystemExit, match="LANGFUSE_PUBLIC_KEY"):
        run(Langfuse(), "connections", env={"LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": ""})


# ---- Topics ----

def test_topics_first_run_saves_the_setup_turns_processing_on_and_starts_the_map():
    server = Langfuse()
    status, lines = run(server, "topics")
    assert status == 0
    assert [p for p, _ in server.mutations] == ["topics.saveSetup", "topics.setAutomaticProcessing", "topics.startRuleSetup"]
    save = server.mutations[0][1]
    want = ui.load("topics.json")["topics"]
    assert save["name"] == "Production agents" and "ruleId" not in save and save["traceIdleMs"] == 600000
    assert save["summary"] == {"provider": "local-super", "model": "nemotron-3-super"}
    assert save["embedding"] == {"provider": "local-embed", "model": "nemotron-3-embed-1b"} and save["embeddingDimensions"] == 1024
    assert save["clustering"] == save["summary"] and save["filter"] == want["filter"]
    assert [f["name"] for f in save["facets"] if f["enabled"]] == ["Intent", "Sentiment", "Outcome", "Issues"]
    assert server.settings["enabled"] is True and "phase selecting" in text(lines)


def test_topics_second_run_changes_nothing_and_a_changed_filter_updates_the_same_map():
    server = Langfuse()
    run(server, "topics")
    server.mutations.clear()
    status, lines = run(server, "topics")
    assert status == 0 and server.mutations == [] and "unchanged" in text(lines)
    server.rules[0]["filter"] = []
    run(server, "topics")
    assert [p for p, _ in server.mutations] == ["topics.saveSetup"]
    assert server.mutations[0][1]["ruleId"] == server.rules[0]["id"] and len(server.rules) == 1
    server.mutations.clear()
    run(server, "--start-map", "topics")                                  # its setup is still running: not started twice
    assert server.mutations == []
    server.setups[server.rules[0]["id"]]["phase"] = "done"
    run(server, "--start-map", "topics")
    assert [p for p, _ in server.mutations] == ["topics.startRuleSetup"]


def test_topics_dry_run_changes_nothing():
    server = Langfuse()
    status, lines = run(server, "--dry-run", "topics")
    assert status == 0 and server.mutations == [] and "would save" in text(lines)


def test_topics_turns_a_switched_off_map_back_on():
    server = Langfuse()
    run(server, "topics")
    server.rules[0]["enabled"] = False
    server.mutations.clear()
    run(server, "topics")
    assert [p for p, _ in server.mutations] == ["topics.setAutomaticProcessing", "topics.setRuleEnabled"]


# ---- reading it back and the queries ----

def test_status_reads_everything_and_prints_no_token():
    server = Langfuse()
    run(server, "all")
    server.mutations.clear()
    status, lines = run(server, "status")
    out = text(lines)
    assert status == 0 and server.mutations == []
    assert "github-issues: GITHUB_DISPATCH" in out and "token ghp_...n" in out and "resume-ask: p95 latency" in out
    assert "map Production agents" in out
    no_secrets(server, lines)


def test_queries_run_every_alert_and_count_the_ones_that_fail():
    server = Langfuse()
    status, lines = run(server, "queries")
    assert status == 0 and text(lines).count("runs ") == len(ui.load("alerts.json")["alerts"])
    server.metrics_status = 400
    status, lines = run(server, "queries")
    assert status == 1 and "FAILS" in text(lines)


def test_login_is_required_for_the_ui_commands():
    with pytest.raises(SystemExit, match="LANGFUSE_UI_PASSWORD"):
        run(Langfuse(), "alerts", env={"LANGFUSE_UI_PASSWORD": ""})


# ---- the files in evals/langfuse/ are what Langfuse's schemas accept (v4.94.0, packages/shared/src/features/monitors) ----

WINDOWS = {"5m", "10m", "15m", "30m", "1h", "2h", "4h", "1d", "2d", "1w"}
VIEWS = {"observations", "scores-numeric", "scores-categorical", "scores-boolean", "billable-units"}
AGGREGATIONS = {"sum", "avg", "count", "max", "min", "p50", "p75", "p90", "p95", "p99", "uniq"}      # not histogram
OPERATORS = {"GT", "GTE", "LT", "LTE", "EQ", "NEQ"}
NO_DATA = {"SUBSTITUTE_ZERO", "SUBSTITUTE_OK", "LAST_SEVERITY", "SHOW_NO_DATA", "NOTIFY_NO_DATA"}
FILTER_OPERATORS = {"boolean": {"=", "<>"}, "stringOptions": {"any of", "none of"}, "arrayOptions": {"any of", "none of", "all of"}}
OBSERVATION_MEASURES = {"count", "latency", "totalCost", "inputCost", "outputCost", "totalTokens", "inputTokens", "outputTokens"}


def test_alerts_json_obeys_langfuses_monitor_schema():
    config = ui.load("alerts.json")
    names = [a["name"] for a in config["alerts"]]
    assert len(names) == len(set(names)) and all(1 <= len(n) <= 200 for n in names)
    automations = {a["name"] for a in config["automations"]}
    assert automations == {"github-issues"}
    for a in config["alerts"]:
        assert a["view"] in VIEWS and a["window"] in WINDOWS and a["thresholdOperator"] in OPERATORS
        assert a["metric"]["aggregation"] in AGGREGATIONS and a["noData"]["mode"] in NO_DATA
        assert a["status"] in ("ACTIVE", "PAUSED") and a["automations"] and set(a["automations"]) <= automations
        assert len(a["tags"]) <= 20 and all(len(t) <= 60 for t in a["tags"]) and len(set(a["tags"])) == len(a["tags"])
        assert a["renotify"] == {"mode": "OFF"} or 1 <= a["renotify"]["intervalMinutes"] <= 10080
        if a["view"] == "observations":
            assert a["metric"]["measure"] in OBSERVATION_MEASURES
        else:
            assert a["metric"]["measure"] in ("value", "count")
        warn, alert = a["warningThreshold"], a["alertThreshold"]
        if warn is not None:
            assert (warn < alert) if a["thresholdOperator"] in ("GT", "GTE") else (warn > alert), a["name"]
        for f in a["filters"]:
            assert f["type"] in FILTER_OPERATORS and f["operator"] in FILTER_OPERATORS[f["type"]], (a["name"], f)
            assert f["type"] == "boolean" or (isinstance(f["value"], list) and f["value"] and len(set(f["value"])) == len(f["value"]))
        assert a["window"] != "1w" or a["name"].endswith("below baseline")          # a week's window is evaluated every 48 hours
        assert not any(f["column"] == "tags" and f["operator"] == "any of" and not f["value"] for f in a["filters"])


def test_alerts_json_matches_the_plan_it_comes_from():
    by_name = {a["name"]: a for a in ui.load("alerts.json")["alerts"]}
    assert (by_name["resume-ask: p95 latency"]["alertThreshold"], by_name["quantlay-desk: p95 latency"]["alertThreshold"]) == (15000, 45000)
    assert by_name["resume-ask: groundedness below baseline"]["alertThreshold"] == pytest.approx(0.852 - 0.10)
    assert by_name["resume-ask: spend over $25 a month"]["alertThreshold"] == pytest.approx(25 * 2 / 30, abs=0.01)
    assert by_name["quantlay site: spend over $25 a month"]["alertThreshold"] == pytest.approx(25 * 2 / 30, abs=0.01)
    assert by_name["quantlay-desk: groundedness below baseline"]["status"] == "PAUSED"
    for agent in ("resume-ask", "quantlay-desk", "quantlay-report-writer"):
        assert f"{agent}: p95 latency" in by_name and f"{agent}: failed runs" in by_name and f"{agent}: tool errors" in by_name
    assert "quantlay-report-writer: spend" in by_name
    for a in by_name.values():                                  # no eval traffic in a production alert
        excluded = [f for f in a["filters"] if f["column"] == "tags" and f["operator"] == "none of"]
        assert len(excluded) == 1 and "eval" in excluded[0]["value"], a["name"]
        writes_reports = any("agent:quantlay-report-writer" in f["value"] for f in a["filters"] if f["operator"] == "any of")
        assert ("tenant:quantlay-research-lab" in excluded[0]["value"]) == writes_reports, a["name"]   # the writer's lab tenant is not production


def test_topics_json_is_what_topics_accepts():
    config = ui.load("topics.json")
    want = config["topics"]
    assert set(want["facets"]) <= set(ui.BUILT_IN_FACETS) and 64 <= want["embeddingDimensions"] <= 2048
    assert 60_000 <= want["traceIdleMs"] <= 3_600_000 and want["traceIdleMs"] % 1000 == 0 and 0 < want["sampling"] <= 1
    providers = {c["provider"] for c in config["connections"]}
    assert {want[s]["provider"] for s in ("summary", "embedding", "clustering")} <= providers
    for slot in ("summary", "embedding", "clustering"):                      # a model the connection lists
        connection = next(c for c in config["connections"] if c["provider"] == want[slot]["provider"])
        assert want[slot]["model"] in connection["customModels"]
    for f in want["filter"]:                    # a Topics rule takes positive operators only (topicRuleFilterError)
        assert f["type"] == "arrayOptions" and f["operator"] in ("any of", "all of")
    assert all(c["baseURL"].startswith("http://") and ".llm.internal:" in c["baseURL"] for c in config["connections"])
    by_provider = {c["provider"]: c for c in config["connections"]}
    assert by_provider["local-super"]["config"] == {"useResponsesApi": True}      # reasoning "none" is sent only on the Responses API
    assert not (ROOT / "evals" / "langfuse" / "alerts.json").read_text().count(TOKEN)
