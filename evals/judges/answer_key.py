"""answer_key (LLM as judge): right, partly right or wrong against the example's answer key.

ask-trajectory's rows carry `reference.answer_key`, what a right answer says in a sentence or two, written from the corpus.
The judge reads the question, the key (with the facts it needs and what counts as partly right) and the answer, and grades:
right (every fact the key needs is stated, and nothing the key contradicts), partly (some of the facts: the new state and not the
old, the first step of a path and not the last) or wrong (the main fact is missing or different, or an earlier or planned state
is given as the answer, or it declines what the key answers). It does not look at the evidence the agent had: that is
`groundedness`. The code version, on the `says` groups, is the evaluator `answer_graded`; this one reads what a list of phrases
cannot. The prompt is prompts/answer_key.<version>.md; the model is the harness's grader unless JUDGE_* says otherwise.

    score   1 right, 0.5 partly, 0 wrong; None when the judge could not be reached, or its reply was not a verdict (never a pass)
    extra   judge, prompt, model, fewshot (how many examples), verdict (right, partly or wrong)
"""

import json
import os
import re
import urllib.request

# --- adapter: the same in every evaluator (tests/test_evals_evaluators.py keeps the copies equal) ----------------------
# Reads a run as LangSmith hands it (a dict or an object: `inputs`, `outputs`, with `messages` or `answer`), the server's
# own trace (`messages`, `input`, `answers`, `policy`), or the record scripts/run_evals.py writes for each example
# (`answer`, `tool_calls`, `retrieved`, `passages`, ...). The record every evaluator reads is `_record(run)`.
TRAILER = re.compile(r"\n\n\(The visitor is looking at [^)]*\.\)\s*$")


def _get(obj, key, default=None):
    found = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    return default if found is None else found


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p if isinstance(p, str) else str(_get(p, "text", "")) for p in content
                       if isinstance(p, str) or _get(p, "type", "text") == "text")
    return "" if content is None else str(content)


def _pick(run, key):
    """`key` on the run, else on its outputs; None when neither has it."""
    for holder in (run, _get(run, "outputs", {})):
        found = _get(holder, key)
        if found is not None:
            return found
    return None


def _human(message):
    return _get(message, "type") == "human" or _get(message, "role") == "user"


def _record(run):
    """{question, answer, tool_calls[{name, args, id, result, status}], invalid_tool_calls, retrieved, candidates,
    passages, notes, policy, answers, status}. None is what the run does not carry, so an evaluator can say "no data"."""
    messages = list(_pick(run, "messages") or [])
    sent = _get(_get(run, "inputs", {}), "messages", []) or _get(_get(run, "input", {}), "messages", [])
    asked = [m for m in messages if _human(m)] or [m for m in sent if _human(m)]
    question = _pick(run, "question") or _get(_get(run, "inputs", {}), "question") or (
        _text(_get(asked[-1], "content")) if asked else "")
    answer = _pick(run, "answer")
    if answer is None:
        after = messages[max((i for i, m in enumerate(messages) if _human(m)), default=-1) + 1:]
        said = [m for m in after if _get(m, "type") == "ai"]
        answer = _text(_get(([m for m in said if not _get(m, "tool_calls")] or said or [{}])[-1], "content"))
    replies = {_get(m, "tool_call_id"): m for m in messages if _get(m, "type") == "tool"}
    calls, invalid = [], []
    for m in messages:
        if _get(m, "type") == "ai":
            for c in _get(m, "tool_calls", []):
                reply = replies.get(_get(c, "id"))
                calls.append({"name": _get(c, "name"), "args": _get(c, "args"), "id": _get(c, "id"),
                              "result": None if reply is None else _text(_get(reply, "content")),
                              "status": None if reply is None else _get(reply, "status")})
            invalid += list(_get(m, "invalid_tool_calls", []))
    given = _pick(run, "tool_calls")       # the runner's record lists them; LangSmith's run outputs may list just names
    if given is not None:
        calls = [{"name": c, "args": {}, "result": None, "status": None} if isinstance(c, str) else c for c in given]
    passages = _pick(run, "passages")
    return {"question": TRAILER.sub("", _text(question)).strip(), "answer": _text(answer).strip(), "tool_calls": calls,
            "invalid_tool_calls": list(_pick(run, "invalid_tool_calls") or invalid), "retrieved": _pick(run, "retrieved"),
            "candidates": _pick(run, "candidates"),
            "passages": None if passages is None else [_text(_get(p, "text", p)) for p in passages],
            "notes": _pick(run, "notes"), "policy": _pick(run, "policy"), "answers": list(_pick(run, "answers") or []),
            "status": _pick(run, "status")}


def _reference(example):
    """What a right run does: the example's `reference` (our datasets), or its `outputs` (the same, in LangSmith)."""
    found = _get(example, "reference") or _get(example, "outputs") or {}
    return found if isinstance(found, dict) else {}
# --- end of the adapter -----------------------------------------------------------------------------------------------


# --- judge: the same in every judge (tests/test_evals_judges.py keeps the copies equal) -------------------------------
# The model: an OpenAI-compatible chat endpoint from the environment. Unset, it is the one the harness grades rubrics on
# (`HARNESS_GRADER`, a fleet card: the agent server's setting; `nemotron-3-super` when that is unset too), at that card's
# URL (`HARNESS_MODEL_FLEET`'s arm for it, else the fleet's built-in address).
#
#     JUDGE_BASE_URL      the endpoint's base URL, ending /v1
#     JUDGE_MODEL         the served model name
#     JUDGE_API_KEY       a bearer token, when the endpoint wants one
#     JUDGE_PROMPT_VERSION  the prompt file to use (default v1): prompts/<judge>.<version>.md
#     JUDGE_FEWSHOT_MAX   the most examples taken from fewshot/<judge>.jsonl (default 6)
#     JUDGE_TIMEOUT       seconds a call may take (default 600)
#     JUDGE_TEMPERATURE, JUDGE_MAX_TOKENS   sent only when set: the model card's own settings apply otherwise
FLEET_URLS = {"nemotron-3-nano-omni": "http://vllm-omni.llm.svc.cluster.local:8600/v1",
              "nemotron-3.5-lightning": "http://vllm-lightning.llm.svc.cluster.local:8601/v1",
              "nemotron-3-super": "http://vllm-super.llm.svc.cluster.local:8602/v1"}
DEFAULT_MODEL = "nemotron-3-super"
HERE = os.path.dirname(os.path.abspath(__file__))
CUT = 3000       # characters of one passage, result or note shown to the judge


def settings(env=None):
    """{base_url, model, api_key} from the environment, as the module's notes say."""
    env = os.environ if env is None else env
    model = env.get("JUDGE_MODEL") or env.get("HARNESS_GRADER") or DEFAULT_MODEL
    url = env.get("JUDGE_BASE_URL")
    if not url:
        try:
            arms = (json.loads(env.get("HARNESS_MODEL_FLEET") or "{}") or {}).get("arms") or []
        except ValueError:
            arms = []
        url = next((a.get("url") for a in arms if a.get("model") == model and a.get("url")), None) or FLEET_URLS.get(model)
    return {"base_url": url, "model": model, "api_key": env.get("JUDGE_API_KEY")}


def chat(messages, config):
    """One chat completion's text; raises on a refusal, a timeout or an empty reply."""
    body = {"model": config["model"], "messages": messages}
    for key, name, kind in (("temperature", "JUDGE_TEMPERATURE", float), ("max_tokens", "JUDGE_MAX_TOKENS", int)):
        if os.environ.get(name):
            body[key] = kind(os.environ[name])
    headers = {"content-type": "application/json", **({"authorization": f"Bearer {config['api_key']}"} if config["api_key"] else {})}
    request = urllib.request.Request(config["base_url"].rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=float(os.environ.get("JUDGE_TIMEOUT") or 600)) as response:
        message = json.loads(response.read())["choices"][0]["message"]
    text = _text(message.get("content"))
    if not text.strip():
        raise ValueError("the model's reply was empty")
    return text


PASS_FAIL = {"pass": 1.0, "fail": 0.0}      # a judge's verdicts and what each scores; a graded judge passes its own to `judged`


def verdict_of(text, labels=tuple(PASS_FAIL)):
    """(verdict, reason) from the model's reply: the last JSON object with a verdict, else a bare `verdict:` line."""
    for found in reversed(re.findall(r"\{[^{}]*\}", text, re.S)):
        try:
            said = json.loads(found)
        except ValueError:
            continue
        if str(said.get("verdict", "")).lower() in labels:
            return str(said["verdict"]).lower(), str(said.get("reason", "")).strip()
    bare = re.findall(r"verdict\W{0,4}(" + "|".join(map(re.escape, labels)) + ")", text, re.I)
    return (bare[-1].lower(), text.strip()[:400]) if bare else (None, text.strip()[:400])


def prompt(judge, version):
    """(system, user template) from prompts/<judge>.<version>.md: the system text, a line `---user---`, the user text."""
    path = os.path.join(HERE, "prompts", f"{judge}.{version}.md")
    with open(path, encoding="utf-8") as handle:
        system, _, user = handle.read().partition("\n---user---\n")
    return system.strip(), user.strip()


def fewshot(judge, limit, scores=PASS_FAIL):
    """Up to `limit` examples from fewshot/<judge>.jsonl, the most recent, as many of the best verdict as the worst where it can
    (a graded judge's middle verdicts are not drawn)."""
    path = os.path.join(HERE, "fewshot", f"{judge}.jsonl")
    if limit < 1 or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    low, high = min(scores, key=scores.get), max(scores, key=scores.get)
    half = (limit + 1) // 2
    fails = _last([r for r in rows if r.get("verdict") == low], half)
    passes = _last([r for r in rows if r.get("verdict") == high], limit - len(fails))
    return [r for r in rows if r in fails or r in passes]


def _last(rows, n):
    return rows[max(len(rows) - n, 0):] if n > 0 else []


def fill(template, values):
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", str(value))
    return template


def evidence_of(record):
    """What the agent could read, as text for the judge: its passages, the tool results, its notes."""
    parts = [f"[passage {i}]\n{p[:CUT]}" for i, p in enumerate(record["passages"] or [], 1)]
    parts += [f"[result of {c['name']}]\n{(c['result'] or '')[:CUT]}" for c in record["tool_calls"] if c["result"]]
    if record["notes"]:
        parts.append(f"[the agent's notes]\n{_text(record['notes'])[:CUT]}")
    return "\n\n".join(parts) or "(none recorded)"


def judged(judge, values, scores=PASS_FAIL):
    """The judge's `{score, comment, extra}`; score None when the judge can't be reached or its reply isn't a verdict.
    `scores` maps each verdict the prompt allows to its score (pass 1, fail 0 unless the judge is graded)."""
    config = settings()
    version = os.environ.get("JUDGE_PROMPT_VERSION") or "v1"
    extra = {"judge": judge, "prompt": version, "model": config["model"]}
    if not config["base_url"]:
        return {"score": None, "comment": f"no judge endpoint: set JUDGE_BASE_URL ({config['model']} has no fleet address)", "extra": extra}
    system, user = prompt(judge, version)
    shots = fewshot(judge, int(os.environ.get("JUDGE_FEWSHOT_MAX") or 6), scores)
    messages = [{"role": "system", "content": system}]
    for shot in shots:
        messages += [{"role": "user", "content": fill(user, {k: shot.get(k, "") for k in values})},
                     {"role": "assistant", "content": json.dumps({"reason": shot.get("reason", ""), "verdict": shot["verdict"]})}]
    messages.append({"role": "user", "content": fill(user, values)})
    try:
        said = chat(messages, config)
    except Exception as error:      # a judge that can't answer scores nothing; it never scores a pass
        return {"score": None, "comment": f"the judge did not answer: {type(error).__name__}: {error}"[:400], "extra": extra}
    verdict, reason = verdict_of(said, tuple(scores))
    extra = {**extra, "fewshot": len(shots), "verdict": verdict}
    if verdict is None:
        return {"score": None, "comment": f"the judge's reply was not a verdict: {reason}", "extra": extra}
    return {"score": scores[verdict], "comment": reason, "extra": extra}
# --- end of the judge block -------------------------------------------------------------------------------------------


GRADES = {"right": 1.0, "partly": 0.5, "wrong": 0.0}


def _expected(reference):
    lines = []
    if reference.get("answer_key"):
        lines.append("Answer key: " + str(reference["answer_key"]))
    if reference.get("says"):
        lines.append("Facts a right answer states (any one alternative in a group does): "
                     + "; ".join("/".join(map(str, group)) for group in reference["says"]))
    if reference.get("partly"):
        lines.append("Partly right: " + str(reference["partly"]))
    return "\n".join(lines) or "(no answer key for this question)"


def perform_eval(run, example=None):
    record, reference = _record(run), _reference(example)
    if not reference.get("answer_key"):
        return {"score": None, "comment": "the example has no `answer_key`", "extra": {"judge": "answer_key"}}
    if not record["answer"]:
        return {"score": 0.0, "comment": "no answer", "extra": {"judge": "answer_key", "verdict": "wrong"}}
    return judged("answer_key", {"question": record["question"], "answer": record["answer"],
                                 "reference": _expected(reference)}, GRADES)
