"""Served retrieval: what retrieve-first actually put in front of the model for a run, read back from the run's
Langfuse trace.

The runner's in-process retrieval (`run_evals.Retrieval`) runs retrieve-first's code on an in-memory store, which
searches exactly. The served agent searches Postgres through pgvector's HNSW index, which is approximate: on
2026-12-08 a filtered search in the projects' docs (`resume-docs`, 1,965 passages beside 27,000 Quantlay vectors)
returned nothing for every question until `hnsw.iterative_scan` was set (quantlay-infra #890), and the in-process
numbers could not show it. This reads the served side.

The run's trace id is its run id hashed (agent-protocol `langfuse_traces.trace_id_of`: the first 16 bytes of the
SHA-256, in hex). The run's first generation's input holds the question and, after it, retrieve-first's block
(`middleware/retrieve_first.py`): its note, then a `From <mount>:` section per mount, each passage under
`[<title> (<path>, lines a-b...)]`. Each mount's documents are listed in the order the block shows them (best first),
once each.

    GET {base}/api/public/v2/observations?traceId=<id>&type=GENERATION&fields=core,io,metrics,usage,model
        (langfuse==5.3.0 `api/observations/raw_client.py` `get_many`: the v2 observations API, Langfuse v4)

A trace arrives in Langfuse a few seconds after its run ends; `served` asks again until it is there or `wait_s` has
passed, and says so when it isn't.
"""

import hashlib
import json
import re
import time

import httpx

KB = "Here is the information from the knowledge base for this question"
SECTION = re.compile(r"^From (/library/[^/\s]+/):$", re.M)
PASSAGE = re.compile(r"^\[[^\n]*?\((/[^,\n]+), lines (\d+)-(\d+)", re.M)


def trace_id_of(run_id):
    """The Langfuse trace id of the run `run_id`, as the server sets it."""
    return hashlib.sha256(run_id.encode("utf-8")).digest()[:16].hex()


def _texts(value):
    """Every string in `value` (a message list, a dict, a string), in order."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


def _sections(model_input):
    """`[(mount, body)]` of the retrieve-first block in a generation's input, in order; [] when it has none. The v2 API
    gives the input as the JSON text of the message list (asked to parse it, `parseIoAsJson`, it gave no observations
    on 2026-12-08), so text that is JSON is decoded first."""
    if isinstance(model_input, str):
        try:
            model_input = json.loads(model_input)
        except ValueError:
            pass
    # The system prompt names the note too (resume-ask.md); the block is the last text that has it and a section.
    text = next((t for t in reversed(list(_texts(model_input))) if KB in t and SECTION.search(t[t.rindex(KB):])), None)
    if text is None:
        return []
    block = text[text.rindex(KB):]
    marks = list(SECTION.finditer(block))
    return [(mark.group(1), block[mark.end():marks[i + 1].start() if i + 1 < len(marks) else len(block)])
            for i, mark in enumerate(marks)]


def parse(model_input):
    """`{mount: [document paths, best first]}` from a generation's input; {} when it holds no retrieve-first block.
    Paths are as the model saw them (`/library/resume/profile/experience.md`)."""
    return {mount: list(dict.fromkeys(m.group(1) for m in PASSAGE.finditer(body)))
            for mount, body in _sections(model_input)}


def passages(model_input):
    """The passages the model was given, in the order it read them: `[{mount, path, lines, text}]`, each text with its
    `[title (path, lines a-b, as of <date>)]` label, as the model read it: a judge checks an answer against this, and an
    answer may cite a title or a date from the label."""
    out = []
    for mount, body in _sections(model_input):
        found = list(PASSAGE.finditer(body))
        for i, m in enumerate(found):
            end = found[i + 1].start() if i + 1 < len(found) else len(body)
            out.append({"mount": mount, "path": m.group(1), "lines": [int(m.group(2)), int(m.group(3))],
                        "text": body[m.start():end].strip()})
    return out


def generations(client, base_url, auth, trace_id):
    """The trace's generations, oldest first: `[{startTime, input, latency, timeToFirstToken, usageDetails, ...}]`."""
    found, cursor = [], None
    while True:
        params = {"traceId": trace_id, "type": "GENERATION", "fields": "core,io,metrics,usage,model", "limit": 50}
        if cursor:
            params["cursor"] = cursor
        response = client.get(f"{base_url.rstrip('/')}/api/public/v2/observations", params=params, auth=auth, timeout=30)
        response.raise_for_status()
        body = response.json()
        found += body.get("data") or []
        cursor = (body.get("meta") or {}).get("cursor")
        if not cursor:
            return sorted(found, key=lambda o: o.get("startTime") or "")


def served(client, base_url, auth, run_id, *, wait_s=90, every_s=5, sleep=time.sleep):
    """What the run's model was given: `{trace_id, mounts: {mount: [paths]}, generations, first_ttft_s, model_s,
    error}`. `mounts` comes from its first generation (the later ones repeat the block); `model_s` sums the
    generations' latencies. `error` says why there is nothing (no trace yet, no block)."""
    trace_id = trace_id_of(run_id)
    deadline = time.monotonic() + wait_s
    while True:
        try:
            found = generations(client, base_url, auth, trace_id)
        except httpx.HTTPError as exc:
            return {"trace_id": trace_id, "mounts": None, "generations": 0, "error": f"{type(exc).__name__}: {exc}"[:200]}
        if found or time.monotonic() >= deadline:
            break
        sleep(every_s)
    if not found:
        return {"trace_id": trace_id, "mounts": None, "generations": 0,
                "error": f"no generation in Langfuse for trace {trace_id} after {wait_s}s"}
    mounts, given = parse(found[0].get("input")), passages(found[0].get("input"))
    ttft = found[0].get("timeToFirstToken")
    latencies = [g.get("latency") for g in found if isinstance(g.get("latency"), int | float)]
    return {"trace_id": trace_id, "mounts": mounts, "passages": given, "generations": len(found),
            "first_ttft_s": ttft if isinstance(ttft, int | float) else None,
            "model_s": round(sum(latencies), 3) if latencies else None,
            "error": None if mounts else "the first generation's input holds no retrieve-first block"}
