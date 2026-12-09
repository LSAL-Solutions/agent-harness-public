"""corpus_agents: the skill corpus's examples run on agents that load their library.

An online evaluator on the agent_harness project's general-planner runs (the skill-corpus loop), read from what the
harness's guards answered (they check each agent against the agent records): wrong, a `skill_eval_examples` call
or a dataset upload refused for an agent that doesn't load its library; right, each skill's examples written and
each dataset uploaded past that check. A run with none of these scores nothing. Upload: evals/skill-corpus/README.md.
"""

import re

DATASET = re.compile(r"/skill-evals/[^/]+/dataset\.json$")
EVALUATOR = re.compile(r"/skill-evals/[^/]+/evaluators/[^/]+\.py$")


def _get(record, key, default=None):
    if isinstance(record, dict):
        return record.get(key, default)
    return getattr(record, key, default)


def _text(content):
    if isinstance(content, str):
        return content
    return "".join(_get(b, "text", "") or "" for b in content or () if _get(b, "type") == "text")


def _calls(run):
    """Each tool call the run made, in order, with its result's text: (name, args, result)."""
    messages = _get(_get(run, "outputs") or {}, "messages") or []
    results = {_get(m, "tool_call_id"): _text(_get(m, "content")) for m in messages if _get(m, "type") == "tool"}
    found = []
    for m in messages:
        if _get(m, "type") == "ai":
            for call in _get(m, "tool_calls") or ():
                args = _get(call, "args") or {}
                found.append((_get(call, "name"), args if isinstance(args, dict) else {}, results.get(_get(call, "id"), "")))
    return found


def _score(good, bad, nothing):
    if not good and not bad:
        return {"score": None, "comment": nothing}
    comment = f"{good} right, {len(bad)} wrong" + ("".join(f"\n- {b}" for b in bad[:12]))
    return {"score": good / (good + len(bad)), "comment": comment[:1900]}


def perform_eval(run):
    good, bad = 0, []
    for name, args, result in _calls(run):
        if name == "skill_eval_examples":
            if "doesn't load" in result:
                bad.append(f"skill_eval_examples({args.get('library')}/{args.get('skill')}): {result[:240]}")
            elif not result.startswith("Not written"):
                good += 1
        elif name == "langsmith_upload_dataset":
            if "don't load their library" in result:
                bad.append(f"upload of {args.get('file_path')}: {result[:240]}")
            elif result.startswith("Uploaded"):
                good += 1
    return _score(good, bad, "no examples written or uploaded in this run")
