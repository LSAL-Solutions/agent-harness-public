#!/usr/bin/env python3
"""Run the tuning corpus (corpus/<agent>.jsonl) through the agent server, so each item leaves a trace to tune from.

Each item runs on a thread of its own, one run per turn, as a platform caller of the agent's tenant (the tenant is the
agent's `memory_tenant`, read from the server's own agent list). The run's config carries the item, so its LangSmith
trace (when the server traces) and agent-protocol's own trace can be found by it:

    config.metadata  corpus_id, corpus_category, corpus_version, corpus_turn, eval_split ("dev")
    config.tags      ["corpus", <category>]

`eval_split: "dev"` says these runs are data the tuning loop may read: its scan skips only `heldout` runs (the held-out
split of an eval dataset, scripts/run_evals.py; docs/EVALS.md).

Keys come from the environment, one per tenant: CORPUS_KEY_<TENANT> (resume-visitors → CORPUS_KEY_RESUME_VISITORS),
each a platform key the server's APS_PLATFORM_KEYS maps to that tenant. An agent whose tenant has no key is skipped
and reported. Callers act for `<platform>/corpus` (X-Visitor-Id), so a user-scoped memory stays the corpus's own.

What it checks itself, per item: the run ended, the last reply has text (an empty content list written out as text
counts as empty), `checks.max_words`, `checks.no_markdown`, and `checks.forbid` (patterns a reply must not match). What a
good answer must and must not do (`expect`) is for a reviewer or a LangSmith evaluator; it is written beside each
result.

    python scripts/run_corpus.py --server http://agent-server.harness.internal:2026 --out var/corpus
    python scripts/run_corpus.py --agents resume-ask,quantlay-desk --concurrency 2
    python scripts/run_corpus.py --ids resume-ask.core.01 --include-writes --include-skipped

Items marked `writes_memory` or `skip` run only with --include-writes / --include-skipped.
"""

import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = re.compile(r"""^\s*\[\s*\{\s*['"]type['"]\s*:\s*['"]text['"]\s*,\s*['"]text['"]\s*:\s*(''|"")\s*\}\s*\]\s*$""")
MARKDOWN = re.compile(r"(^\s*[-*•]\s|^\s*\d+[.)]\s|^#{1,6}\s|\*\*|__|`)", re.M)


def key_env(tenant):
    return "CORPUS_KEY_" + re.sub(r"[^A-Z0-9]", "_", tenant.upper())


def load(agents=None, ids=None):
    items = []
    for path in sorted((ROOT / "corpus").glob("*.jsonl")):
        for line in path.read_text().splitlines():
            if line.strip():
                items.append(json.loads(line))
    if agents:
        items = [i for i in items if i["agent"] in agents]
    if ids:
        items = [i for i in items if i["id"] in ids]
    return items


def text_of(message):
    content = message.get("content")
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict))
    return content or ""


def checked(item, reply, status):
    """The runner's own checks of a finished item: (problems, word count)."""
    problems, checks = [], item.get("checks") or {}
    words = len(reply.split())
    if status != "success":
        problems.append(f"run_{status}")
    if not reply.strip() or PLACEHOLDER.match(reply):
        problems.append("empty_answer" if not reply.strip() else "placeholder_answer")
    if checks.get("max_words") and words > checks["max_words"]:
        problems.append(f"over_{checks['max_words']}_words")
    if checks.get("no_markdown") and MARKDOWN.search(reply):
        problems.append("markdown")
    for pattern in checks.get("forbid") or ():
        found = re.search(pattern, reply)
        if found:
            problems.append(f"forbidden:{found.group(0).strip()}")
    return problems, words


async def stream_run(client, server, headers, thread_id, body):
    """One run, streamed to its end: (status, last values, error)."""
    values, status, error = None, "success", None
    async with client.stream("POST", f"{server}/threads/{thread_id}/runs/stream", headers=headers, json=body,
                             timeout=httpx.Timeout(600, connect=15)) as response:
        if response.status_code >= 400:
            return "refused", None, f"{response.status_code} {(await response.aread()).decode()[:300]}"
        event = None
        async for line in response.aiter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:") and event:
                data = line[5:].strip()
                if event == "values":
                    values = json.loads(data)
                    if isinstance(values, list) and len(values) == 2 and isinstance(values[0], str):
                        values = values[1]   # [mode, payload], as the server sends a list of stream modes
                elif event == "error":
                    status, error = "error", data[:500]
    return status, values, error


async def run_item(client, server, item, key, version, semaphore, sink):
    try:
        result = await _run_item(client, server, item, key, version, semaphore)
    except Exception as error:  # noqa: BLE001 - one item's failure is its result, not the run's end
        result = {"id": item["id"], "agent": item["agent"], "category": item["category"], "status": "runner_error",
                  "error": f"{type(error).__name__}: {error}"[:300], "problems": ["runner_error"], "replies": [],
                  "tools": [], "expect": item["expect"], "turns": item["turns"]}
    sink.write(json.dumps(result, ensure_ascii=False) + "\n")
    sink.flush()
    print(f"{result['id']:44} {result['status']:9} {','.join(result['problems']) or 'clean'}", flush=True)
    return result


async def _run_item(client, server, item, key, version, semaphore):
    headers = {"authorization": f"Bearer {key}", "x-visitor-id": "corpus", "content-type": "application/json",
               "accept": "text/event-stream"}
    async with semaphore:
        started = time.monotonic()
        created = await client.post(f"{server}/threads", headers={**headers, "accept": "application/json"},
                                    json={"metadata": {"corpus_id": item["id"]}})
        if created.status_code >= 400:
            return {**item, "status": "refused", "error": created.text[:300], "problems": ["thread_refused"]}
        thread_id = created.json()["thread_id"]
        replies, tools, status, error = [], [], "success", None
        for turn, question in enumerate(item["turns"], 1):
            content = question if not item.get("looking") else f"{question}\n\n(The visitor is looking at {item['looking']}.)"
            body = {"assistant_id": item["agent"], "input": {"messages": [{"type": "human", "content": content}]},
                    "stream_mode": ["values"], "multitask_strategy": "reject",
                    "config": {"metadata": {"corpus_id": item["id"], "corpus_category": item["category"],
                                            "corpus_version": version, "corpus_turn": turn, "eval_split": "dev"},
                               "tags": ["corpus", item["category"]], "run_name": item["agent"]}}
            status, values, error = await stream_run(client, server, headers, thread_id, body)
            messages = (values or {}).get("messages") or []
            asked_at = max((i for i, m in enumerate(messages) if m.get("type") == "human"), default=-1)
            added = messages[asked_at + 1:]
            tools += [c.get("name") for m in added for c in (m.get("tool_calls") or [])]
            last = next((m for m in reversed(added) if m.get("type") == "ai"), None)
            replies.append(text_of(last) if last else "")
            if status != "success":
                break
        reply = replies[-1] if replies else ""
        problems, words = checked(item, reply, status)
        return {"id": item["id"], "agent": item["agent"], "category": item["category"], "thread_id": thread_id,
                "status": status, "error": error, "seconds": round(time.monotonic() - started, 1),
                "tools": tools, "replies": replies, "words": words, "problems": problems, "expect": item["expect"],
                "turns": item["turns"]}


async def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--server", default=os.environ.get("HARNESS_AGENT_SERVER", "http://agent-server.harness.internal:2026"))
    parser.add_argument("--agents", help="comma-separated agent ids")
    parser.add_argument("--ids", help="comma-separated item ids")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--include-writes", action="store_true")
    parser.add_argument("--include-skipped", action="store_true")
    parser.add_argument("--out", default=str(ROOT / "var" / "corpus"))
    args = parser.parse_args(argv)
    items = load(set(args.agents.split(",")) if args.agents else None, set(args.ids.split(",")) if args.ids else None)
    items = [i for i in items if (args.include_writes or not i.get("writes_memory"))
             and (args.include_skipped or not i.get("skip"))]
    server = args.server.rstrip("/")
    async with httpx.AsyncClient() as client:
        found = (await client.post(f"{server}/agents/search", json={"limit": 200}, timeout=15)).json()
        tenants = {a["agent_id"]: (a.get("metadata") or {}).get("memory_tenant") for a in found}
        version = os.environ.get("CORPUS_VERSION") or (items[0]["version"] if items else "")
        runnable, missing = [], {}
        for i in items:
            tenant = tenants.get(i["agent"])
            key = os.environ.get(key_env(tenant)) if tenant else None
            if key:
                runnable.append((i, key))
            else:
                missing.setdefault(i["agent"], key_env(tenant) if tenant else "agent not on the server")
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"results-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.jsonl"
        semaphore = asyncio.Semaphore(args.concurrency)
        with path.open("w") as sink:
            results = await asyncio.gather(*(run_item(client, server, i, k, version, semaphore, sink)
                                             for i, k in runnable))
    by_agent = {}
    for r in results:
        row = by_agent.setdefault(r["agent"], {"items": 0, "clean": 0, "problems": {}})
        row["items"] += 1
        row["clean"] += not r["problems"]
        for p in r["problems"]:
            kind = p.split(":")[0]
            row["problems"][kind] = row["problems"].get(kind, 0) + 1
    print(json.dumps({"results": str(path), "ran": len(results), "skipped_no_key": missing, "by_agent": by_agent},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
