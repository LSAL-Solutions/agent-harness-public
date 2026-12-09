"""`publish_report` (`harness.publish`): an agent's finished report, sent where its workflow says it goes.

A workflow names the destination (`publish:` in WORKFLOW.md):

    publish:
      target: quantlay-reports
      function: writer.publish_game_report

The agent writes its finished report to a file (one JSON object: `write_file`, `edit_file`) and its last step is the tool
call `publish_report(path)`. The call is small, however long the report: the model does not write the report out a
second time as an argument (vLLM's streaming parser delivers a large object argument only when it is complete, three
minutes of silence at 30 tokens/s, and a 22 KB string the model re-emits is as wrong the second time as the first), and a
mistake is mended with an `edit_file` of the line it names. The file's JSON is read, checked against the report's model
(`tools.quantlay_report`), and sent to the target's database for the run's tenant, through a login that can do nothing
but run the function:

    select <function>(answer jsonb, request jsonb, provenance jsonb)

`HARNESS_PUBLISH_DSNS` names each target's database by tenant, `{"quantlay-reports": {"quantlay-research-lab":
"postgresql://...", ...}}`. `request` is what the run answers: the data of the event that started it
(agent-protocol's `aps_event`), else the first JSON object in its first message. `provenance` names the run, its
thread and its agent. The run's policy is asked first, as for any tool call (`publish.<target>`, effect `outward`).

A report that isn't JSON (the line and column, with the text around it) or is the wrong shape (each field named), and the
database's refusals (SQLSTATE class `PB4`, each problem named), come back to the model, which fixes the file and calls it
again, as often as it needs.
Anything else (`PB5`, a tenant with no database, a policy that says no, a database that stays down through `RETRIES`)
comes back as "not published" with the reason, and a published report as `{target, tenant, status, ...}` (status
`published`, or `duplicate` for a request the database already has a report for).

Nothing else steers the run (owner, 2026-10-16: "remove all these guards, the model was not claiming to be done"): no
reminder to publish, no check at the end. The run ends when the model stops calling tools.
"""

import asyncio
import json
import os
import re
import time

from langchain.tools import ToolRuntime
from langchain_core.messages import HumanMessage
from langchain_core.tools import StructuredTool
from pydantic import ValidationError

from agent_harness.backend.workflows import load
from agent_harness.tools.quantlay_report import QuantlayResearchReportV2

TOOL = "publish_report"
RETRIES = (2, 10, 30)  # seconds before each further try of a database that can't be reached
REFUSED = "Publishing refused your report."
FIRST_JSON = re.compile(r"```(?:json)?\s*\n(\{.*?\})\s*\n```", re.DOTALL)


class PublishFailed(RuntimeError):
    """The report can't be published; the tool says why."""


class Refused(Exception):
    """The target refused the report (SQLSTATE class PB4): the model can fix what it names."""


def request_of(messages, configurable):
    """What the run answers: the data of the event that started it, else the first JSON object in its first
    message (an event's data, or the request itself); None when there is neither."""
    event = configurable.get("aps_event")
    if isinstance(event, dict) and isinstance(event.get("data"), dict):
        return event["data"]
    first = next((m for m in messages if isinstance(m, HumanMessage)), None)
    if first is None:
        return None
    for candidate in [first.text, *FIRST_JSON.findall(first.text)]:
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            data = value.get("data")
            return data if isinstance(data, dict) and "object" not in value else value
    return None


def destination(state):
    """`{target, function}` where the run's workflow sends its report, or None when it names none."""
    name = state.get("_workflow")
    flow = load(name) if name else None
    return dict(flow.publish) if flow is not None and flow.publish else None


class Publisher:
    """The database side of publishing and the tool that uses it. One per agent build."""

    SNIPPET = 90   # characters of the report either side of a JSON error, as the model is shown it

    def __init__(self, env=None, *, backend=None, connect=None, sleep=time.sleep):
        """`env`: where `HARNESS_PUBLISH_DSNS` is read (the process's environment by default); `backend`: where the
        agent's files are (the report is read from it); `connect(dsn)`: a database connection (psycopg's, autocommit),
        for tests; `sleep`: between tries."""
        self.env, self.backend, self._connect, self.sleep = env, backend, connect, sleep

    # ---- the tool ----

    def tools(self):
        return (StructuredTool.from_function(
            func=self.publish, coroutine=self.apublish, name=TOOL,
            description=(
                "Publish your finished report as this game's edition: your last step. `path` is the file you wrote the "
                "report to, one JSON object in the shape the workflow's contract gives (for example "
                "/knowledge/game-reports/<request.id>/report.json). If the file isn't valid JSON, is the wrong shape or the "
                "datastore refuses it you get every problem found, with where: mend the file with edit_file and call this "
                "again with the same path. When it says published, stop; there is nothing further to do. Only a report "
                "that is complete and source-bound belongs here.")),)

    def publish(self, path: str, runtime: ToolRuntime):
        return self._publish(path, runtime)

    async def apublish(self, path: str, runtime: ToolRuntime):
        return await asyncio.to_thread(self._publish, path, runtime)

    # ---- what happens on a call ----

    def _publish(self, path, runtime):
        state = runtime.state
        sent = destination(state)
        if sent is None:
            return "Not published: this run's workflow names nowhere to publish to."
        target, function = sent["target"], sent["function"]
        answer, problem = self._report(path)
        if answer is None:
            return f"{REFUSED} {problem}"
        try:
            plan = self._plan(state, runtime, target, function, answer)
            result = self._write(plan)
        except Refused as refusal:
            return f"{REFUSED} {refusal} Mend {path} with edit_file and call {TOOL} again with the same path."
        except PublishFailed as failed:
            return str(failed)
        return json.dumps({"target": target, "tenant": plan["tenant"], **(result or {})})

    # ---- the report's file ----

    def _text(self, path):
        """The file's text, or the reason it can't be read."""
        if self.backend is None:
            return None, "this agent has no files to read the report from"
        if not isinstance(path, str) or not path.startswith("/"):
            return None, f"{path!r} is not a path: give the file's absolute path, such as /knowledge/game-reports/<id>/report.json"
        try:
            reply = self.backend.download_files([path])[0]
        except Exception as error:   # noqa: BLE001 - a backend that can't say is the model's to hear
            return None, f"{path} can't be read ({type(error).__name__})."
        if reply.error or reply.content is None:
            return None, f"{path} can't be read ({reply.error or 'no such file'}): write the report there with write_file first."
        return reply.content.decode("utf-8", errors="replace"), None

    def _report(self, path):
        """The report in `path` as the object the database takes, or what is wrong with it and where."""
        text, problem = self._text(path)
        if text is None:
            return None, problem
        try:
            value = json.loads(text)
        except json.JSONDecodeError as error:
            near = text[max(0, error.pos - self.SNIPPET):error.pos + self.SNIPPET]
            return None, (f"{path} isn't valid JSON: {error.msg} at line {error.lineno}, column {error.colno} (character "
                          f"{error.pos} of {len(text)}), near: {near!r}. Mend it with edit_file and call {TOOL} again "
                          "with the same path.")
        try:
            report = QuantlayResearchReportV2.model_validate(value)
        except ValidationError as error:
            return None, self.invalid(error, path)
        return report.model_dump(mode="json", exclude_none=True), None

    @staticmethod
    def invalid(error, path):
        """What the model is told when the report's shape is wrong: each field and what it needs."""
        found = error.errors()
        lines = [f"{'.'.join(str(part) for part in each['loc']) or 'report'}: {each['msg']}" for each in found[:30]]
        more = f" ({len(found) - 30} more)" if len(found) > 30 else ""
        return (f"{path} is the wrong shape: " + "; ".join(lines) + more + f". Mend it with edit_file and call {TOOL} "
                "again with the same path.")

    def _plan(self, state, runtime, target, function, answer):
        """What to send, or `PublishFailed` saying why this run can't publish."""
        config = runtime.config or {}
        configurable = config.get("configurable") or {}
        request = request_of(state.get("messages") or [], configurable)
        if request is None:
            raise PublishFailed(f"{target}: not published: the run answers no request (no event, and no JSON object "
                                "in its first message)")
        from agent_harness.backend.namespaces import caller

        tenant = caller(runtime)[0]
        dsn = self._dsns().get(target, {}).get(tenant)
        if not dsn:
            raise PublishFailed(f"{target}: not published: no database for tenant {tenant} (HARNESS_PUBLISH_DSNS)")
        from agent_harness.middleware.approvals import run_policy

        policy = run_policy()
        if policy is not None:
            decision = policy.tool(f"publish.{target}", {"tenant": tenant, "function": function}, effect="outward")
            if decision.effect != "allow":
                raise PublishFailed(f"{target}: not published: the policy says {decision.effect} "
                                    f"({', '.join(decision.rules) or 'no rule allows it'})")
        provenance = {"runId": (config.get("metadata") or {}).get("aps_run_id") or configurable.get("run_id"),
                      "threadId": configurable.get("thread_id"), "agent": configurable.get("assistant_id")}
        return {"target": target, "function": function, "tenant": tenant, "dsn": dsn, "answer": answer,
                "request": request, "provenance": {k: str(v) for k, v in provenance.items() if v}}

    def _dsns(self):
        env = os.environ if self.env is None else self.env
        raw = env.get("HARNESS_PUBLISH_DSNS") or "{}"
        try:
            found = json.loads(raw)
        except ValueError:
            raise PublishFailed("HARNESS_PUBLISH_DSNS isn't JSON") from None
        return found if isinstance(found, dict) else {}

    # ---- the database ----

    def connect(self, dsn):
        if self._connect is not None:
            return self._connect(dsn)
        import psycopg

        return psycopg.connect(dsn, autocommit=True, connect_timeout=10)

    def _write(self, plan):
        """The function's answer for the plan; `Refused` for the contract's problems, `PublishFailed` otherwise."""
        import psycopg
        from psycopg import sql

        schema, function = plan["function"].split(".")
        query = sql.SQL("select {}.{}(%s::jsonb, %s::jsonb, %s::jsonb)").format(sql.Identifier(schema),
                                                                              sql.Identifier(function))
        values = (json.dumps(plan["answer"]), json.dumps(plan["request"]), json.dumps(plan["provenance"]))
        for attempt in range(len(RETRIES) + 1):
            try:
                with self.connect(plan["dsn"]) as conn:
                    return conn.execute(query, values).fetchone()[0]
            except psycopg.Error as error:
                state = getattr(error, "sqlstate", None) or ""
                said = getattr(getattr(error, "diag", None), "message_primary", None) or str(error)
                if state.startswith("PB4"):
                    raise Refused(said) from None
                if isinstance(error, psycopg.OperationalError) and not state and attempt < len(RETRIES):
                    self.sleep(RETRIES[attempt])
                    continue
                raise PublishFailed(f"{plan['target']}: not published: {said}") from None
        raise AssertionError("unreachable")
