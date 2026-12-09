#!/usr/bin/env python3
"""Turn a Langfuse alert into a GitHub issue: one issue per alert, opened when the alert first fires and commented on after.

Run by `.github/workflows/langfuse-alert.yml` on a `repository_dispatch` event of type `langfuse-alert`, which Langfuse's
GitHub-dispatch automation sends (scripts/langfuse_ui.py makes the automation). Standard library only: the runner has no
httpx. The event is read from the file GitHub names in `GITHUB_EVENT_PATH`, never put through a shell.

    python scripts/langfuse_alert_issue.py                  # in the workflow: GITHUB_EVENT_PATH, GITHUB_REPOSITORY, GITHUB_TOKEN
    python scripts/langfuse_alert_issue.py --dry-run FILE   # print the issue or comment an event file would make; no GitHub

The event's `client_payload` is Langfuse's monitor-alert envelope (worker/src/queues/webhooks.ts, executeGitHubDispatchAction,
which posts `{event_type, client_payload: <envelope>}`; the envelope is MonitorWebhookQueueEventSchema in packages/shared/src/
features/monitors/scheduler/types.ts, read at Langfuse v4.94.0):

    {"id": "<execution id>", "timestamp": ..., "type": "monitor-alert", "apiVersion": "v1",
     "payload": {"monitorId", "projectId", "monitorName", "severity": "ALERT|WARNING|OK|NO_DATA|UNKNOWN|PAUSED",
                 "metric": {"measure", "aggregation"}, "view", "metricValue", "thresholdOperator": "GT|GTE|LT|LTE|EQ|NEQ",
                 "alertThreshold", "warningThreshold", "window", "fromTimestamp", "toTimestamp", "timestamp", "alertedAt",
                 "filters", "permalink", "dataPermalink", "message": {"title", "body"}}}

Past GitHub's 65,535-character limit Langfuse sends `payload.filters` empty and `message.body` replaced, with a top-level
`truncation` object; the issue says so. Everything else in the payload is optional here: a field that is missing is left out.

The rule, per alert (its `monitorId` is the key; a hidden marker in the issue's body carries it):

    severity ALERT or WARNING, no open issue    open one: `Langfuse alert: <name>`, label `langfuse-alert`
    any severity, an open issue                 comment on it (severity, value, threshold, window, the links); never a second issue
    OK, NO_DATA, UNKNOWN or PAUSED, no open one nothing: a recovery has nothing to open
    never                                       close an issue: a person closes it, after reading why it fired. An alert that fires
                                                again while its issue is open comments on it; once closed, the next firing opens a new one

Anything the alert's own text carries (its name, the message) goes in with `@` defanged, so it cannot mention anyone.
The token needs `issues: write`. Exit status 1 for an event that is not a Langfuse alert, 2 when GitHub refuses a call.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
LABEL = "langfuse-alert"
LABEL_COLOR = "d93f0b"
LABEL_DESCRIPTION = "Opened by a Langfuse alert (.github/workflows/langfuse-alert.yml)"
OPENING = ("ALERT", "WARNING")
SYMBOLS = {"GT": ">", "GTE": ">=", "LT": "<", "LTE": "<=", "EQ": "=", "NEQ": "!="}
BODY_LIMIT, FILTER_LIMIT, NAME_LIMIT = 8000, 1500, 200


class NotAnAlert(Exception):
    """The event is not a Langfuse monitor alert."""


class GitHubError(Exception):
    """GitHub refused a call; `status` is its HTTP status, None when it was never reached."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def defang(text):
    """Text from the alert, with `@` made unable to mention anyone (a zero-width space after it)."""
    return str(text).replace("@", "@​")


def cut(text, limit):
    text = str(text)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def alert_of(event):
    """The alert in a repository_dispatch event: `(envelope, payload)`, or NotAnAlert."""
    envelope = (event or {}).get("client_payload")
    if not isinstance(envelope, dict) or envelope.get("type") != "monitor-alert":
        raise NotAnAlert("client_payload is not a Langfuse monitor-alert envelope (type != monitor-alert)")
    payload = envelope.get("payload")
    if not isinstance(payload, dict) or not payload.get("monitorId"):
        raise NotAnAlert("the alert has no payload.monitorId")
    return envelope, payload


def marker(monitor_id):
    return f"<!-- langfuse-alert: {monitor_id} -->"


def title_of(payload):
    return f"Langfuse alert: {cut(defang(payload.get('monitorName') or payload['monitorId']), NAME_LIMIT)}"


def _number(value):
    return f"{value:g}" if isinstance(value, int | float) and not isinstance(value, bool) else str(value)


def facts(payload):
    """The alert's measured facts, as `(label, text)` pairs; a fact the payload lacks is left out."""
    metric = payload.get("metric") or {}
    rows = [("Severity", f"**{payload.get('severity', 'UNKNOWN')}**")]
    if metric:
        rows.append(("Metric", f"`{metric.get('aggregation')}({payload.get('view', '')}.{metric.get('measure')})`"))
    if "metricValue" in payload:
        rows.append(("Value", "no data" if payload["metricValue"] is None else f"`{_number(payload['metricValue'])}`"))
    symbol = SYMBOLS.get(payload.get("thresholdOperator"), "")
    limits = []
    if payload.get("alertThreshold") is not None:
        limits.append(f"alert `{symbol} {_number(payload['alertThreshold'])}`")
    if payload.get("warningThreshold") is not None:
        limits.append(f"warning `{symbol} {_number(payload['warningThreshold'])}`")
    if limits:
        rows.append(("Threshold", ", ".join(limits)))
    if payload.get("window"):
        span = f" ({payload['fromTimestamp']} to {payload['toTimestamp']})" if payload.get("fromTimestamp") else ""
        rows.append(("Window", f"last {payload['window']}{span}"))
    if payload.get("timestamp"):
        rows.append(("Evaluated", str(payload["timestamp"])))
    return rows


def links(payload):
    out = []
    if payload.get("permalink"):
        out.append(f"[The alert in Langfuse]({payload['permalink']})")
    if payload.get("dataPermalink"):
        out.append(f"[The data in the window]({payload['dataPermalink']})")
    return out


def render(envelope, payload, *, first):
    """The text of an issue body (`first`) or of a comment on one."""
    lines = []
    if first:
        lines += [f"Langfuse alert **{defang(payload.get('monitorName') or payload['monitorId'])}** fired.", ""]
    lines += ["| | |", "|---|---|", *[f"| {label} | {text} |" for label, text in facts(payload)], ""]
    message = payload.get("message") or {}
    if message.get("body"):
        lines += ["> " + line for line in cut(defang(message["body"]), BODY_LIMIT).splitlines()] + [""]
    lines += [" · ".join(links(payload))] if links(payload) else []
    if payload.get("filters"):
        lines += ["", "<details><summary>Filters</summary>", "", "```json",
                  cut(json.dumps(payload["filters"], ensure_ascii=False, indent=2), FILTER_LIMIT), "```", "</details>"]
    if envelope.get("truncation"):
        fields = ", ".join(envelope["truncation"].get("truncatedFields") or [])
        lines += ["", f"_Langfuse cut this payload for GitHub's size limit ({fields}); the alert page has the rest._"]
    if first:
        lines += ["", "A person closes this issue once they have read why it fired. While it is open, each later firing, "
                      "warning and recovery of this alert is a comment here; once closed, the next firing opens a new one.",
                  "", marker(payload["monitorId"])]
    return "\n".join(lines).strip() + "\n"


def comment_heading(payload):
    return f"**{payload.get('severity', 'UNKNOWN')}**" + (f" · {payload['timestamp']}" if payload.get("timestamp") else "")


class GitHub:
    """The four calls this needs, over urllib: the token goes in a header and nowhere else."""

    def __init__(self, repo, token, opener=urllib.request.urlopen):
        self.repo, self.token, self.opener = repo, token, opener

    def call(self, method, path, body=None):
        request = urllib.request.Request(f"{API}/repos/{self.repo}{path}", method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                                                  "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "agent-harness-langfuse-alert"})
        try:
            with self.opener(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            raise GitHubError(f"{method} {path}: {error.code} {error.read()[:200].decode('utf-8', 'replace')}",
                              error.code) from None
        except urllib.error.URLError as error:
            raise GitHubError(f"{method} {path}: {error.reason}") from None


def find_open(api, monitor_id):
    """The open issue carrying the alert's marker, or None. Lists the open issues with the label, page by page."""
    wanted = marker(monitor_id)
    page = 1
    while True:
        issues = api.call("GET", f"/issues?state=open&labels={LABEL}&per_page=100&page={page}") or []
        for issue in issues:
            if "pull_request" not in issue and wanted in (issue.get("body") or ""):
                return issue
        if len(issues) < 100:
            return None
        page += 1


def ensure_label(api):
    """The label, made when missing (422 says it exists)."""
    try:
        api.call("POST", "/labels", {"name": LABEL, "color": LABEL_COLOR, "description": LABEL_DESCRIPTION})
    except GitHubError as error:
        if error.status != 422:
            raise


def handle(event, api):
    """Act on one event: returns what it did, as `('opened'|'commented'|'ignored', issue number or None)`."""
    envelope, payload = alert_of(event)
    existing = find_open(api, payload["monitorId"])
    if existing:
        api.call("POST", f"/issues/{existing['number']}/comments",
                 {"body": f"{comment_heading(payload)}\n\n{render(envelope, payload, first=False)}"})
        return "commented", existing["number"]
    if payload.get("severity") not in OPENING:
        return "ignored", None
    ensure_label(api)
    made = api.call("POST", "/issues", {"title": title_of(payload), "body": render(envelope, payload, first=True),
                                        "labels": [LABEL]})
    return "opened", made.get("number")


class Preview:
    """A stand-in for GitHub that prints the calls: `--dry-run`."""

    def call(self, method, path, body=None):
        if method == "GET":
            return []
        print(f"{method} {path}")
        if body:
            for key in ("title", "body"):
                if key in body:
                    print(f"--- {key} ---\n{body[key]}")
        return {"number": 0}


def main(argv=None, opener=urllib.request.urlopen, environ=None):
    environ = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(description="Open or update the GitHub issue of a Langfuse alert.")
    parser.add_argument("event_file", nargs="?", help="a repository_dispatch event file (default: GITHUB_EVENT_PATH)")
    parser.add_argument("--dry-run", action="store_true", help="print what would be sent; call no API")
    args = parser.parse_args(argv)
    path = args.event_file or environ.get("GITHUB_EVENT_PATH")
    if not path:
        parser.error("no event: pass a file or set GITHUB_EVENT_PATH")
    with open(path, encoding="utf-8") as handle_file:
        event = json.load(handle_file)
    if args.dry_run:
        api = Preview()
    else:
        repo, token = environ.get("GITHUB_REPOSITORY"), environ.get("GITHUB_TOKEN")
        if not repo or not token:
            print("GITHUB_REPOSITORY and GITHUB_TOKEN are required", file=sys.stderr)
            return 2
        api = GitHub(repo, token, opener)
    try:
        did, number = handle(event, api)
    except NotAnAlert as error:
        print(f"not a Langfuse alert: {error}", file=sys.stderr)
        return 1
    except GitHubError as error:
        print(f"GitHub refused: {error}", file=sys.stderr)
        return 2
    print(f"{did}" + (f" issue #{number}" if number else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
