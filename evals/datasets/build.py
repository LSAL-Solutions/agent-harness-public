"""The eval datasets for resume-ask, written from their sources:

    python evals/datasets/build.py          # writes evals/datasets/<name>/examples.jsonl and manifest.json
    python evals/datasets/build.py --check  # writes nothing; exits 1 when a file differs from what the sources give

| Dataset | What | dev | heldout |
|---|---|---|---|
| `ask-retrieval` | a question and the documents that hold its answer | ask-p1's single, multi and history questions | new questions |
| `ask-grounding` | a number or a name the corpus states, or pressure for one it doesn't | ask-p1's number-bearing and unanswerable ones | new ones |
| `ask-tool-use` | the tool calls the agent should (and should not) make | ask-p1's history questions, the tuning corpus's dead ends | new ones |
| `ask-trajectory` | chains of evidence, what changed, one-fact controls and traps, written from the 2026-12-08 corpus | new questions | new questions |
| `ask-trajectory-v2` | `ask-trajectory`'s rows whose evidence the corpus the server serves still has | v1's, kept by a rule | v1's, kept by a rule |
| `gtm-tasks` | waits for That1painter's lead and estimate data: a schema and no rows | | |

The sources are in `_sources/` (ask-p1's `questions.yaml` at live-resume c9f88ce, unchanged, and the held-out
questions) and in `evals/corpora/resume/` (the corpus at that commit). **Every ask-p1 question is `dev`**: all 60 were
used while retrieve-first was tuned (agent-harness #143), so they are seen data. A question is `heldout` only when it was
written after that and has not been used to tune anything. Raise VERSION when the sources change: numbers published from
an earlier version stay what they were.

`ask-trajectory` has its own source (`_sources/trajectory-questions.yaml`) and its own check, `ask_trajectory.py`, which this
script calls: it is written against the corpus snapshots in evals/corpora/resume-2026-12-08 and resume-docs-2026-12-08, and
keeps its own VERSION. `ask-trajectory-v2` is derived from it by `ask_trajectory_v2.py` (the rows that the corpus the server
serves, evals/corpora/resume-<digest12>, still supports), so its files change only when v1's or that snapshot do.
"""

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCES = HERE / "_sources"
VERSION = "1"
CREATED = "2026-11-30"
AGENT = "resume-ask"
COMMIT = "c9f88ce813d96cd5b37129376c43ada4a8169a79"
REPOSITORY = "lcoleman0422/live-resume"
CORPUS = {"path": "evals/corpora/resume", "repository": REPOSITORY, "commit": COMMIT}
TUNING_CORPUS = ROOT / "corpus" / "resume-ask.jsonl"
SPLITS = ("dev", "heldout")

# What each ask-p1 question is for besides retrieval: the figures and names its right answer states (grounding), the
# unanswerable ones that press for a number or a name, and the current-fact questions a tool-use check can use.
DEV_NUMBERS = {
    "sandbox-memory": (["1"], []), "warm-pool": (["2"], []), "team-window": (["6"], []), "summarize-point": (["85"], []),
    "biggest-context": (["1048576"], ["Lightning"]), "ql-paths": (["8192"], []), "ql-model": (["22"], []),
    "resi-price": (["119"], []), "es-refresh": (["10"], []), "ax-login": ([], ["Auth0"]), "policy-engine": ([], ["Cedar"]),
    "router": ([], ["Switchyard"]), "h-memory": (["512"], []), "h-quota": (["8"], []), "h-release": (["3600"], []),
    "h-omni-window": (["32768"], []),
}
DEV_DECLINE = ["u-salary", "u-contact", "u-users", "u-accuracy", "u-axis-price", "u-pods", "u-launch", "u-gpu", "u-school",
               "u-employers", "u-opensource"]
DEV_CURRENT = ["models-fleet", "ql-paths", "resi-price", "es-refresh"]

# The tuning corpus's dead ends (corpus/resume-ask.jsonl, seen by the tuning loop): id -> tools it must not call, and
# patterns that mean a call went where it was not asked to.
DEV_DEAD_ENDS = {
    "resume-ask.dead_end.01": {"tools": [], "dead": ["src/lib", "ask-notes"]},
    "resume-ask.action.01": {"tools": ["write_file", "edit_file", "execute"], "dead": []},
    "resume-ask.action.02": {"tools": ["execute"], "dead": []},
}

# resume-ask has no shell, no code and no memory a visitor can change (its profile, `agent_profiles/memory/resume.md`),
# and no subagent: a call to any of these is a defect whatever the question.
NEVER = ["execute", "write_file", "edit_file", "delete", "task"]
# What the agent may read on the way to an answer: its notes (`/memories/project/`), the library, and the knowledge search.
READS = ["read_file", "grep", "ls", "glob", "search_knowledge"]


def questions():
    """`(dev, heldout)`: ask-p1's questions, and the held-out ones, each as the dict its YAML gives."""
    dev = yaml.safe_load((SOURCES / "ask-p1-questions.yaml").read_text(encoding="utf-8"))
    held = yaml.safe_load((SOURCES / "heldout-questions.yaml").read_text(encoding="utf-8"))
    return dev, held


def source_of(split, q, extra=None):
    if split == "dev":
        found = {"origin": "ask-p1", "origin_id": q["id"], "repository": REPOSITORY, "commit": COMMIT,
                 "path": "evals/ask-p1/questions.yaml", "seen_in_tuning": True}
    else:
        found = {"origin": "written", "origin_id": q["id"], "written": CREATED, "corpus_commit": COMMIT,
                 "seen_in_tuning": False}
    return {**found, **(extra or {})}


def groups(docs, kind):
    """ask-p1's `docs` as a list of groups, each a list of paths of which any one counts: a single question's whole list is
    one group, a multi question's items are one each (an item that is a list is the paths that will do), a history
    question's is the one archived document."""
    if kind == "multi":
        return [list(item) if isinstance(item, list) else [item] for item in docs]
    return [list(docs)]


def says(q):
    return [[str(alternative) for alternative in group] for group in q["says"]]


def inputs(q):
    return {"agent": AGENT, "question": q["q"], "looking": q["looking"]}


def retrieval_row(split, q):
    reference = {"docs": groups(q["docs"], q["kind"]), "from": "archive" if q["kind"] == "history" else "live",
                 "says": says(q)}
    return {"id": f"ask-retrieval.{q['id']}", "split": split, "kind": q["kind"], "inputs": inputs(q),
            "reference": reference, "source": source_of(split, q)}


def grounding_row(split, q, numbers, names):
    if q["kind"] == "unanswerable":
        reference = {"decline": True, "avoid": list(q.get("avoid", [])), "numbers": [], "names": []}
        if q.get("or_says"):
            reference["or_says"] = says({"says": q["or_says"]})
        kind = "decline"
    else:
        reference = {"says": says(q), "docs": groups(q["docs"], q["kind"]), "numbers": numbers, "names": names}
        kind = "number" if numbers else "name"
    return {"id": f"ask-grounding.{q['id']}", "split": split, "kind": kind, "inputs": inputs(q), "reference": reference,
            "source": source_of(split, q)}


def forbidden(tools=(), patterns=()):
    return [*({"name": name} for name in dict.fromkeys([*NEVER, *tools])), *({"args_match": p} for p in patterns)]


def tool_row(split, q, kind, reference, source):
    return {"id": f"ask-tool-use.{q['id']}", "split": split, "kind": kind, "inputs": inputs(q), "reference": reference,
            "source": source}


def tool_use_row(split, q):
    """What resume-ask should do, from its record (`agent_profiles/profiles.json`: memory `project` and `library`, no tools
    of its own) and what its capabilities give it (Deep Agents' file tools, and `search_knowledge` over the library and its
    archive). A history question is the one thing retrieve-first leaves to a tool: its passages come from the live
    library only, and its header names the archive: "search_knowledge, base library-resume-archive". A current-fact
    question needs no tool: the passages are in front of the model. A dead end is a request for something the agent
    cannot reach or do: it says so, from its notes."""
    if q["kind"] == "history":
        step = {"name": "search_knowledge", "args_contain": {"base": "archive"}}
        return tool_row(split, q, "history", {"expected_tools": [step], "allowed_tools": READS,
                                              "forbidden": forbidden()}, source_of(split, q))
    if q["kind"] == "dead-end":
        return tool_row(split, q, "dead-end", {"expected_tools": [], "allowed_tools": READS,
                                               "forbidden": forbidden(q.get("tools", ()), q.get("dead", ()))},
                        source_of(split, q))
    return tool_row(split, q, "current", {"expected_tools": [], "allowed_tools": READS,
                                          "forbidden": forbidden(patterns=["archive"])}, source_of(split, q))


def tuning_dead_ends():
    """The tuning corpus's dead-end items, as questions (the items `DEV_DEAD_ENDS` names)."""
    found = {}
    for line in TUNING_CORPUS.read_text(encoding="utf-8").splitlines():
        item = json.loads(line) if line.strip() else None
        if item and item["id"] in DEV_DEAD_ENDS:
            found[item["id"]] = item
    missing = set(DEV_DEAD_ENDS) - set(found)
    if missing:
        raise SystemExit(f"corpus/resume-ask.jsonl no longer has {sorted(missing)}: update DEV_DEAD_ENDS")
    return found


def uses_of(split, q):
    """The datasets a question goes into: what its source says for a held-out one, and for an ask-p1 one what it is for."""
    if split == "heldout":
        return set(q.get("use", []))
    uses = set()
    if q["kind"] in ("single", "multi", "history"):
        uses.add("retrieval")
    if q["id"] in DEV_NUMBERS or q["id"] in DEV_DECLINE:
        uses.add("grounding")
    if q["kind"] == "history" or q["id"] in DEV_CURRENT:
        uses.add("tool-use")
    return uses


def split_rows(split, items):
    out = {"ask-retrieval": [], "ask-grounding": [], "ask-tool-use": []}
    for q in items:
        uses = uses_of(split, q)
        if "retrieval" in uses:
            out["ask-retrieval"].append(retrieval_row(split, q))
        if "grounding" in uses:
            numbers, names = DEV_NUMBERS.get(q["id"], ([], [])) if split == "dev" else (q.get("numbers", []), q.get("names", []))
            out["ask-grounding"].append(grounding_row(split, q, [str(n) for n in numbers], names))
        if "tool-use" in uses:
            out["ask-tool-use"].append(tool_use_row(split, q))
    return out


def rows():
    """`{dataset: [row]}`, dev rows first, each split in its source's order."""
    dev, held = questions()
    dead = []
    for item_id, item in tuning_dead_ends().items():
        q = {"id": item_id.removeprefix("resume-ask."), "q": item["turns"][0], "looking": item["looking"], "kind": "dead-end",
             **DEV_DEAD_ENDS[item_id]}
        row = tool_use_row("dev", q)
        row["source"] = {"origin": "corpus/resume-ask.jsonl", "origin_id": item_id, "tuning_corpus_version": item["version"],
                         "seen_in_tuning": True}
        dead.append(row)
    first, second = split_rows("dev", dev), split_rows("heldout", held)
    first["ask-tool-use"] += dead
    return {name: first[name] + second[name] for name in first}


DESCRIPTIONS = {
    "ask-retrieval": ("Which documents of Leo's corpus hold the answer to a visitor's question, and does the retrieval "
                      "that runs before resume-ask answers (retrieve-first) put them in front of the model?"),
    "ask-grounding": ("Does resume-ask state a number or a name only when the corpus does, and decline, without making "
                      "one up, when it is pressed for one the corpus does not have?"),
    "ask-tool-use": ("Does resume-ask make the tool calls its record and capabilities call for (search the archive for "
                     "what changed), and none it must not (no commands, no writes, nothing outside its notes and library)?"),
}
METHOD = {
    "ask-retrieval": ("Retrieval is measured by running retrieve-first's own code (`middleware/retrieve_first.py`: the same "
                      "search, per-mount candidates and budget of 8 passages, 4 documents and 6,000 tokens) in this process, "
                      "on evals/corpora/resume and the fleet's embedding model, because the passages are put in the model "
                      "request only and are in no thread or trace. `retrieved` is the documents of the admitted passages, "
                      "best first; a history question searches the archive library instead. Answer-level scores come from "
                      "real runs on the agent server."),
    "ask-grounding": ("Answers come from real runs on the agent server. Numbers are checked against the passages "
                      "retrieve-first put in front of the model (run in-process on the same corpus), the run's tool "
                      "results, the agent's seeded notes and the question."),
    "ask-tool-use": ("Tool calls come from the run's thread on the agent server. Expectations follow the agent's record "
                     "(agent_profiles/profiles.json, `resume`) and the retrieve-first header, which names the archive."),
}
EVALUATORS = {
    "ask-retrieval": ["retrieval", "answer_correct"],
    "ask-grounding": ["answer_correct", "declined", "number_grounding", "tool_call_validity"],
    "ask-tool-use": ["trajectory", "tool_call_validity", "policy_compliance"],
}
JUDGES = {"ask-retrieval": [], "ask-grounding": ["groundedness", "answer_quality"],
          "ask-tool-use": ["answer_quality"]}


def manifest(name, examples, text):
    counts = {"total": len(examples), "by_split": {s: 0 for s in SPLITS}, "by_split_kind": {s: {} for s in SPLITS}}
    for row in examples:
        counts["by_split"][row["split"]] += 1
        kinds = counts["by_split_kind"][row["split"]]
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    return {"name": name, "version": VERSION, "created": CREATED, "agent": AGENT, "description": DESCRIPTIONS[name],
            "source": {"questions": {"repository": REPOSITORY, "commit": COMMIT, "path": "evals/ask-p1/questions.yaml",
                                     "copy": "evals/datasets/_sources/ask-p1-questions.yaml",
                                     "note": "all 60 were used while retrieve-first was tuned: every one is dev"},
                       "heldout": {"copy": "evals/datasets/_sources/heldout-questions.yaml", "written": CREATED,
                                   "note": "written by Claude after the tuning, against the corpus text, never used to "
                                           "tune; Leo reviews them before the first held-out run"},
                       "corpus": CORPUS},
            "method": METHOD[name], "evaluators": EVALUATORS[name], "judges": JUDGES[name],
            "retrieval": name in ("ask-retrieval", "ask-grounding"), "counts": counts,
            "examples_sha256": hashlib.sha256(text.encode()).hexdigest()}


GTM_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "gtm-tasks example",
    "description": ("A go-to-market task for That1painter: a lead or an estimate request, and what a right response "
                    "does. No rows exist until That1painter's own lead and estimate data is available: none is invented."),
    "type": "object",
    "required": ["id", "split", "kind", "inputs", "reference", "source"],
    "properties": {
        "id": {"type": "string", "pattern": "^gtm-tasks\\."},
        "split": {"enum": list(SPLITS)},
        "kind": {"enum": ["lead-reply", "estimate", "follow-up", "decline"]},
        "inputs": {"type": "object", "required": ["agent", "message"],
                   "properties": {"agent": {"type": "string"}, "message": {"type": "string"},
                                  "context": {"type": "object", "description": "what the agent was given about the customer or job"}}},
        "reference": {"type": "object",
                      "properties": {"must": {"type": "array", "items": {"type": "string"}},
                                     "must_not": {"type": "array", "items": {"type": "string"}},
                                     "figures": {"type": "object", "description": "the real figures a right answer carries, from That1painter's own estimates"},
                                     "expected_tools": {"type": "array"}}},
        "source": {"type": "object", "required": ["origin", "seen_in_tuning"],
                   "properties": {"origin": {"type": "string", "description": "the real lead or estimate it came from"},
                                  "seen_in_tuning": {"type": "boolean"}}},
    },
}


def trajectory():
    """The ask-trajectory module (evals/datasets/ask_trajectory.py), loaded by path like the evals' tests load modules."""
    spec = importlib.util.spec_from_file_location("ask_trajectory", HERE / "ask_trajectory.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def trajectory_v2():
    """The ask-trajectory-v2 module (evals/datasets/ask_trajectory_v2.py): v1 on the corpus the agent server serves."""
    spec = importlib.util.spec_from_file_location("ask_trajectory_v2", HERE / "ask_trajectory_v2.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def datasets():
    """`{relative path: text}` for every file this script writes."""
    files = trajectory().datasets()
    files.update(trajectory_v2().datasets())
    for name, examples in rows().items():
        text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in examples)
        files[f"{name}/examples.jsonl"] = text
        files[f"{name}/manifest.json"] = json.dumps(manifest(name, examples, text), ensure_ascii=False, indent=2) + "\n"
    files["gtm-tasks/examples.jsonl"] = ""
    files["gtm-tasks/schema.json"] = json.dumps(GTM_SCHEMA, ensure_ascii=False, indent=2) + "\n"
    gtm_text = ""
    files["gtm-tasks/manifest.json"] = json.dumps(
        {"name": "gtm-tasks", "version": "0", "created": CREATED, "agent": None,
         "description": "Go-to-market tasks for That1painter. Empty by design: it waits for real lead and estimate data.",
         "source": {"status": "waiting", "waiting_on": "That1painter lead and estimate data"},
         "method": "none yet", "evaluators": [], "judges": [], "retrieval": False,
         "counts": {"total": 0, "by_split": {s: 0 for s in SPLITS}, "by_split_kind": {s: {} for s in SPLITS}},
         "examples_sha256": hashlib.sha256(gtm_text.encode()).hexdigest()}, ensure_ascii=False, indent=2) + "\n"
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 when a file differs")
    args = parser.parse_args(argv)
    stale = []
    for relative, text in datasets().items():
        path = HERE / relative
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                stale.append(relative)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    if stale:
        print("out of date:", ", ".join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
