"""scripts/langfuse_alert_issue.py against a fake GitHub: what an alert's repository_dispatch event becomes (an issue, then
comments), that one alert never has two open issues, what a recovery does, that the text of an alert cannot mention anyone,
how a bad event and a refusing GitHub end, and that the workflow is what its comments say. No network."""

import copy
import io
import json
import re
import urllib.error

import pytest

from evals_support import ROOT, load

issue = load("scripts/langfuse_alert_issue.py", "langfuse_alert_issue")

PAYLOAD = {"monitorId": "monitor_abc123", "projectId": "agent-harness", "monitorName": "resume-ask: p95 latency", "severity": "ALERT",
           "timestamp": "2026-12-09T10:30:00.000Z", "fromTimestamp": "2026-12-08T10:30:00.000Z", "toTimestamp": "2026-12-09T10:30:00.000Z",
           "permalink": "https://langfuse.ctechgrp.com/project/agent-harness/alerts/monitor_abc123",
           "dataPermalink": "https://langfuse.ctechgrp.com/project/agent-harness/observations?from=x",
           "message": {"title": "[ALERT] resume-ask: p95 latency",
                       "body": "`p95(observations.latency) = 16200 ms` over the last **1d**\nThis is **above** the **ALERT** threshold of `15000 ms`"},
           "view": "observations", "filters": [{"column": "tags", "type": "arrayOptions", "operator": "any of", "value": ["agent:resume-ask"]}],
           "window": "1d", "metric": {"measure": "latency", "aggregation": "p95"}, "metricValue": 16200.0, "thresholdOperator": "GT",
           "alertThreshold": 15000, "warningThreshold": 10000}


def event(**changes):
    payload = {**copy.deepcopy(PAYLOAD), **changes}
    return {"action": "langfuse-alert", "client_payload": {"id": "exec-1", "timestamp": "2026-12-09T10:30:01.000Z",
                                                          "type": "monitor-alert", "apiVersion": "v1", "payload": payload}}


class GitHub:
    """A fake GitHub issues API: what handle() calls, kept as GitHub would."""

    def __init__(self, *, labels_exist=False, fail=None):
        self.issues, self.calls, self.labels_exist, self.fail = [], [], labels_exist, fail

    def call(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.fail == (method, path.split("?")[0]):
            raise issue.GitHubError(f"{method} {path}: 500 boom", 500)
        if method == "GET" and path.startswith("/issues?"):
            page = int(re.search(r"[?&]page=(\d+)", path).group(1))
            assert "labels=langfuse-alert" in path and "state=open" in path
            open_ones = [i for i in self.issues if i["state"] == "open" and issue.LABEL in i["labels"]]
            return open_ones[(page - 1) * 100:page * 100]
        if method == "POST" and path == "/labels":
            if self.labels_exist:
                raise issue.GitHubError("POST /labels: 422 already_exists", 422)
            return {}
        if method == "POST" and path == "/issues":
            made = {"number": len(self.issues) + 1, "state": "open", "title": body["title"], "body": body["body"],
                    "labels": body["labels"], "comments": []}
            self.issues.append(made)
            return made
        if method == "POST" and re.fullmatch(r"/issues/\d+/comments", path):
            self.issues[int(path.split("/")[2]) - 1]["comments"].append(body["body"])
            return {}
        raise AssertionError((method, path))

    def writes(self):
        return [(m, p) for m, p, _ in self.calls if m != "GET"]


def test_an_alert_opens_an_issue_with_its_label_marker_and_facts():
    api = GitHub()
    assert issue.handle(event(), api) == ("opened", 1)
    made = api.issues[0]
    assert made["title"] == "Langfuse alert: resume-ask: p95 latency" and made["labels"] == ["langfuse-alert"]
    body = made["body"]
    assert "<!-- langfuse-alert: monitor_abc123 -->" in body
    for fact in ("| Severity | **ALERT** |", "| Metric | `p95(observations.latency)` |", "| Value | `16200` |",
                 "alert `> 15000`, warning `> 10000`", "last 1d (2026-12-08T10:30:00.000Z to 2026-12-09T10:30:00.000Z)",
                 "[The alert in Langfuse](https://langfuse.ctechgrp.com/project/agent-harness/alerts/monitor_abc123)",
                 "[The data in the window](", "> `p95(observations.latency) = 16200 ms` over the last **1d**", "agent:resume-ask"):
        assert fact in body, fact


def test_a_second_firing_comments_on_the_open_issue_and_never_opens_another():
    api = GitHub()
    issue.handle(event(), api)
    assert issue.handle(event(severity="WARNING", metricValue=11000.0), api) == ("commented", 1)
    assert issue.handle(event(severity="ALERT"), api) == ("commented", 1)
    assert len(api.issues) == 1 and len(api.issues[0]["comments"]) == 2
    assert api.issues[0]["comments"][0].startswith("**WARNING** · 2026-12-09T10:30:00.000Z")
    assert "| Value | `11000` |" in api.issues[0]["comments"][0]
    assert "<!-- langfuse-alert" not in api.issues[0]["comments"][0]


def test_two_alerts_have_two_issues_and_one_alerts_id_is_not_a_prefix_match():
    api = GitHub()
    issue.handle(event(), api)
    issue.handle(event(monitorId="monitor_abc1234", monitorName="other"), api)
    assert [i["number"] for i in api.issues] == [1, 2]
    assert issue.handle(event(monitorId="monitor_abc12"), api) == ("opened", 3)      # a prefix of an id is another alert


def test_a_recovery_comments_on_an_open_issue_but_never_closes_it_and_opens_none():
    api = GitHub()
    assert issue.handle(event(severity="OK"), api) == ("ignored", None) and api.writes() == []
    issue.handle(event(), api)
    assert issue.handle(event(severity="OK", metricValue=4000.0), api) == ("commented", 1)
    assert api.issues[0]["state"] == "open" and api.issues[0]["comments"][0].startswith("**OK**")
    assert not any(m in ("PATCH", "PUT", "DELETE") for m, _, _ in api.calls)


@pytest.mark.parametrize("severity", ["NO_DATA", "UNKNOWN", "PAUSED", "OK"])
def test_a_state_that_is_not_a_breach_opens_nothing(severity):
    api = GitHub()
    assert issue.handle(event(severity=severity), api)[0] == "ignored" and api.writes() == []


def test_a_closed_issue_is_not_reused():
    api = GitHub()
    issue.handle(event(), api)
    api.issues[0]["state"] = "closed"
    assert issue.handle(event(), api) == ("opened", 2) and len(api.issues) == 2


def test_more_than_a_page_of_open_alert_issues_is_searched_in_full():
    api = GitHub()
    for n in range(130):
        issue.handle(event(monitorId=f"m{n}", monitorName=f"alert {n}"), api)
    assert issue.handle(event(monitorId="m0"), api) == ("commented", 1)
    assert issue.handle(event(monitorId="m129"), api) == ("commented", 130)
    assert len([c for c in api.calls if c[0] == "GET"]) >= 3


def test_the_label_is_made_before_the_first_issue_and_an_existing_one_is_fine():
    api = GitHub()
    issue.handle(event(), api)
    assert api.writes()[0] == ("POST", "/labels")
    exists = GitHub(labels_exist=True)
    assert issue.handle(event(), exists) == ("opened", 1)


def test_an_at_sign_in_the_alert_cannot_mention_anyone():
    api = GitHub()
    hostile = event(monitorName="ping @octocat", message={"title": "t", "body": "cc @someone and @org/team"})
    issue.handle(hostile, api)
    out = api.issues[0]["title"] + api.issues[0]["body"]
    assert not re.search(r"@(?!​)\w", out) and "@​octocat" in out


def test_a_payload_without_the_optional_fields_still_renders():
    api = GitHub()
    bare = {"client_payload": {"type": "monitor-alert", "payload": {"monitorId": "m1", "severity": "ALERT"}}}
    assert issue.handle(bare, api) == ("opened", 1)
    assert api.issues[0]["title"] == "Langfuse alert: m1" and "| Severity | **ALERT** |" in api.issues[0]["body"]
    assert "None" not in api.issues[0]["body"]


def test_a_value_of_null_says_no_data_and_a_cut_payload_says_so():
    api = GitHub()
    cut = event(metricValue=None)
    cut["client_payload"]["truncation"] = {"payloadTruncated": True, "truncatedFields": ["payload.filters", "payload.message.body"]}
    issue.handle(cut, api)
    body = api.issues[0]["body"]
    assert "| Value | no data |" in body and "Langfuse cut this payload" in body and "payload.filters" in body


def test_a_long_message_is_cut():
    api = GitHub()
    issue.handle(event(message={"title": "t", "body": "x" * 50_000}), api)
    assert len(api.issues[0]["body"]) < 12_000


@pytest.mark.parametrize("bad", [{}, {"client_payload": None}, {"client_payload": {"type": "prompt-version", "payload": {}}},
                                 {"client_payload": {"type": "monitor-alert", "payload": {"severity": "ALERT"}}},
                                 {"client_payload": {"type": "monitor-alert", "payload": "x"}}])
def test_an_event_that_is_not_an_alert_is_refused(bad):
    with pytest.raises(issue.NotAnAlert):
        issue.handle(bad, GitHub())


# ---- main: the event file, the environment, the exit status ----

def write_event(tmp_path, payload=None):
    path = tmp_path / "event.json"
    path.write_text(json.dumps(payload or event()))
    return str(path)


def test_main_reads_the_event_from_github_event_path_and_calls_the_issues_api(tmp_path, capsys):
    calls = []

    def opener(request, timeout):
        calls.append((request.get_method(), request.full_url, request.headers["Authorization"], request.data))
        method = request.get_method()
        return _Response(b"[]" if method == "GET" else b'{"number": 7}')

    env = {"GITHUB_EVENT_PATH": write_event(tmp_path), "GITHUB_REPOSITORY": "LSAL-Solutions/agent-harness", "GITHUB_TOKEN": "ghs_secret"}
    assert issue.main([], opener=opener, environ=env) == 0
    assert capsys.readouterr().out.strip() == "opened issue #7"
    assert [c[0] for c in calls] == ["GET", "POST", "POST"]
    assert calls[0][1].startswith("https://api.github.com/repos/LSAL-Solutions/agent-harness/issues?state=open&labels=langfuse-alert")
    assert calls[1][1].endswith("/labels") and calls[2][1].endswith("/issues")
    assert all(c[2] == "Bearer ghs_secret" for c in calls)


class _Response:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_main_exit_status_for_a_bad_event_a_missing_token_and_a_refusing_github(tmp_path, capsys):
    env = {"GITHUB_EVENT_PATH": write_event(tmp_path, {"client_payload": {"type": "prompt-version"}}),
           "GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "t"}
    assert issue.main([], opener=lambda *a, **k: _Response(b"[]"), environ=env) == 1
    assert "not a Langfuse alert" in capsys.readouterr().err
    assert issue.main([], environ={**env, "GITHUB_TOKEN": ""}) == 2

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(b'{"message":"Resource not accessible"}'))

    env["GITHUB_EVENT_PATH"] = write_event(tmp_path)
    assert issue.main([], opener=refuse, environ=env) == 2
    err = capsys.readouterr().err
    assert "GitHub refused" in err and "403" in err


def test_dry_run_prints_the_issue_and_calls_nothing(tmp_path, capsys):
    assert issue.main(["--dry-run", write_event(tmp_path)], environ={}) == 0
    out = capsys.readouterr().out
    assert "POST /issues" in out and "Langfuse alert: resume-ask: p95 latency" in out and "<!-- langfuse-alert: monitor_abc123 -->" in out


# ---- the workflow ----

def test_the_workflow_listens_for_the_alert_event_with_the_least_permission_and_pinned_actions():
    text = (ROOT / ".github" / "workflows" / "langfuse-alert.yml").read_text()
    assert re.search(r"repository_dispatch:\s+types: \[langfuse-alert\]", text)
    assert re.search(r"permissions:\s+contents: read\s+issues: write", text)
    uses = re.findall(r"uses: (\S+)", text)
    assert uses and all(re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", u) for u in uses), uses
    assert "scripts/langfuse_alert_issue.py" in text and "${{ github.event" not in text          # the payload is never put in a command
    assert "cancel-in-progress: false" in text and "persist-credentials: false" in text


def test_the_event_type_of_the_automation_is_the_one_the_workflow_listens_for():
    config = json.loads((ROOT / "evals" / "langfuse" / "alerts.json").read_text())
    workflow = (ROOT / ".github" / "workflows" / "langfuse-alert.yml").read_text()
    assert f"types: [{config['automations'][0]['eventType']}]" in workflow
    assert config["automations"][0]["url"] == "https://api.github.com/repos/LSAL-Solutions/agent-harness/dispatches"
