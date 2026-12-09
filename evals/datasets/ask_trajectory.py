"""ask-trajectory: the questions that test whether a ranker follows a chain of evidence, and the check that every row is true.

    python evals/datasets/ask_trajectory.py check [FILE ...]   # validate source rows (default: the dataset's own source)
    python evals/datasets/build.py [--check]                   # writes (or checks) examples.jsonl and manifest.json

The hypothesis under test (evals/experiments/ask-trajectory-rankers.yaml): an evidence ranker that follows links between
passages beats plain top-k cosine on questions that need more than one passage, ties it on one-passage questions, and gives
fewer answers that rest on outdated, planned, contradicted or withheld evidence ("turnovers").

Four kinds, each written from the corpus snapshot in evals/corpora/resume-2026-12-08 (the notes, library `resume`) and
evals/corpora/resume-docs-2026-12-08 (the projects' documentation, library `resume-docs`), never from how a ranker does:

    single_fact    the control: one fact, one passage
    what_changed   the answer needs the earlier state and the current one (the corpus says "previously", "no longer",
                   "replaced" ...); `forbidden` is the earlier state given as current
    multi_step     the answer needs two or three passages, each only relevant once the one before it is read; every step
                   after the first has the `link` that connects it (a named component, file, note or link)
    turnover_trap  the nearest passage invites a wrong answer (outdated, planned, withheld, or contradicted elsewhere);
                   `trap` says which and why

A source row (evals/datasets/_sources/trajectory-questions.yaml), the file `check` reads:

    id, kind, looking, q                 the question as a visitor asks it, and the section of the site they are on
    split                                dev or heldout (assigned once, in the source file; a draft has none)
    answer_key                           what a right answer says, one to three sentences, only from the evidence
    says                                 groups of alternatives, answer_correct's semantics: one group per fact the answer
                                         states (what_changed: the current state, then the earlier one; multi_step: one per
                                         step); answer_graded makes it right / partly / wrong
    partly                               optional: what a partly right answer is, for the judge
    steps                                the required evidence, in order: [{role, link?, docs: [{path, quotes: [...]}]}]; the
                                         docs of one step are alternatives (any one counts), each with the exact lines of
                                         that file that make the step required
    forbidden                            [{kind: outdated|planned|contradicts|withheld, claim, match, regex, source: {path,
                                         quote}}] and [{path, why, source?}]: what turnover and turnover_judge look for
    why_top_k_misses | trap              multi_step and what_changed: why plain top-k similarity to the question would not
                                         find every step; turnover_trap: the passage that invites the wrong answer and why

`check` fails (exit 1) when a row is not what it says: a path that is not in the snapshot or is not public, a quote that is
not in its file (white space read as one space), an answer key that does not say what `says` asks or that the turnover
evaluator flags, a step that does not link to the one before, a duplicate or an unnatural question.
"""

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
EVALS = HERE.parent
ROOT = EVALS.parent
SOURCES = HERE / "_sources"
SOURCE_FILE = SOURCES / "trajectory-questions.yaml"
NAME = "ask-trajectory"
VERSION = "1"
CREATED = "2026-12-08"
AGENT = "resume-ask"
SPLITS = ("dev", "heldout")
KINDS = ("single_fact", "what_changed", "multi_step", "turnover_trap")
PREFIX = {"single_fact": "sf", "what_changed": "wc", "multi_step": "ms", "turnover_trap": "tt"}
COUNTS = {"heldout": {"single_fact": 10, "what_changed": 25, "multi_step": 25, "turnover_trap": 10},
          "dev": {"single_fact": 8, "what_changed": 8, "multi_step": 8, "turnover_trap": 8}}
LOOKING = {"the harness", "the site plan", "Axis Learning", "MyLiveResi.app", "Quantlay", "the estate console"}
ROLES = {"single_fact": {"fact"}, "what_changed": {"before", "change", "after"}, "multi_step": {"hop1", "hop2", "hop3"},
         "turnover_trap": {"fact"}}
FORBIDDEN_KINDS = ("outdated", "planned", "contradicts", "withheld")
SAME_DOCUMENT_APART = 2000     # characters between the two states of a what_changed that sit in one document
K = 8            # the documents that can be in the context: 4 per mount (retrieve-first's Budget), two mounts
BUDGET = {"passages": 8, "documents": 4, "tokens": 6000, "per": "mount"}
SNAPSHOT_DATE = "2026-12-08"
IMAGE = "registry.local:5000/personal/resume-corpus@sha256:8c46250a1e00cbea96f947f523c95dba1270092dc2062e7b261550fd75a33382"
LIBRARIES = {
    "resume": {"path": "evals/corpora/resume-2026-12-08", "source": "evals/corpora/resume-2026-12-08.SOURCE.json",
               "mount": "/library/resume/"},
    "resume-docs": {"path": "evals/corpora/resume-docs-2026-12-08", "source": "evals/corpora/resume-docs-2026-12-08.SOURCE.json",
                    "mount": "/library/resume-docs/"},
}


def evaluator(name):
    path = EVALS / "evaluators" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"trajectory_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def squash(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def corpus(libraries=None):
    """`{path: {library, file, text, public}}` for every file of the two snapshots (`libraries`: another pair, in the shape of
    LIBRARIES): the paths a passage is cited by (the path within its library). A file a manifest marks `public: false` is
    there, with public False: the loader never loads it."""
    found = {}
    for library, spec in (libraries or LIBRARIES).items():
        root = ROOT / spec["path"]
        manifest = yaml.safe_load((root / "manifest.yaml").read_text(encoding="utf-8")) or {}
        for file in sorted(root.rglob("*")):
            if not file.is_file() or file.name == "manifest.yaml":
                continue
            path = "/" + file.relative_to(root).as_posix()
            public = (manifest.get(path) or {}).get("public", True) is not False
            if path in found:
                raise SystemExit(f"{path} is in both libraries: a path must name one document")
            found[path] = {"library": library, "file": file, "public": public,
                           "text": squash(file.read_text(encoding="utf-8")) if file.suffix == ".md" else ""}
    return found


# ---- the source rows ------------------------------------------------------------------------------------------------

def load(paths=None):
    rows = []
    for path in paths or [SOURCE_FILE]:
        rows += yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []
    return rows


def words(text):
    return set(re.findall(r"[a-z0-9']+", str(text).lower()))


def reserved_questions():
    """The questions of the other datasets, which an ask-trajectory question must not be a rewording of."""
    out = []
    for name in ("ask-p1-questions.yaml", "heldout-questions.yaml"):
        out += [q["q"] for q in yaml.safe_load((SOURCES / name).read_text(encoding="utf-8"))]
    return out


def check_row(src, found):
    """The errors of one source row (an empty list when it is what it says), against the corpus `found`."""
    errors = []
    kind, rid = src.get("kind"), src.get("id", "?")

    def err(message):
        errors.append(f"{rid}: {message}")

    if kind not in KINDS:
        return [f"{rid}: kind {kind!r} is not one of {', '.join(KINDS)}"]
    if not re.fullmatch(PREFIX[kind] + r"-[a-z0-9]+(?:-[a-z0-9]+)*", str(rid)):
        err(f"the id must be {PREFIX[kind]}-<slug>")
    if src.get("looking") not in LOOKING:
        err(f"looking {src.get('looking')!r} is not one of {sorted(LOOKING)}")
    question = str(src.get("q", ""))
    if not 25 <= len(question) <= 320 or not question[:1].isupper():
        err("the question should be a sentence of 25 to 320 characters, capitalised")
    if re.search(r"\b(?:hop|step|chain|passage|document|corpus|path|quote)\b", question, re.I):
        err("the question talks about the dataset (hop, step, chain, passage, document, corpus, path, quote), not as a visitor would")
    key = str(src.get("answer_key", ""))
    if not 20 <= len(key) <= 700:
        err("answer_key should be 20 to 700 characters")
    says = src.get("says")
    if not (isinstance(says, list) and says and all(isinstance(g, list) and g and all(isinstance(a, str) and a.strip() for a in g)
                                                     for g in says)):
        err("says must be a list of groups of alternatives (strings)")
        says = []
    graded = evaluator("answer_graded")
    for group in says:
        if not graded._has(key, group):
            err(f"no alternative of says group {group} is in the answer_key")
    if kind in ("what_changed", "multi_step") and len(says) < 2:
        err("says needs a group for each fact: at least two")
    steps = src.get("steps")
    if not isinstance(steps, list) or not steps:
        err("steps must list the required evidence")
        steps = []
    wanted = {"single_fact": (1, 1), "what_changed": (2, 3), "multi_step": (2, 3), "turnover_trap": (1, 3)}[kind]
    if steps and not wanted[0] <= len(steps) <= wanted[1]:
        err(f"{kind} has {wanted[0]} to {wanted[1]} steps, not {len(steps)}")
    seen_paths, roles, positions = [], [], []
    for index, step in enumerate(steps):
        role = step.get("role")
        roles.append(role)
        if role not in ROLES[kind]:
            err(f"step {index + 1}: role {role!r} is not one of {sorted(ROLES[kind])}")
        if kind == "multi_step" and role != f"hop{index + 1}":
            err(f"step {index + 1}: roles run hop1, hop2, hop3 in order")
        if kind in ("multi_step",) and index > 0 and len(squash(step.get("link", ""))) < 15:
            err(f"step {index + 1}: a multi_step step after the first says how it links to the one before (`link`)")
        docs = step.get("docs")
        if not isinstance(docs, list) or not docs:
            err(f"step {index + 1}: docs must list the document(s) that state it")
            continue
        for doc in docs:
            path = doc.get("path")
            document = found.get(path)
            if document is None or not path.endswith(".md"):
                err(f"step {index + 1}: {path} is not a document in the snapshot")
                continue
            if not document["public"]:
                err(f"step {index + 1}: {path} is public: false")
            quotes = doc.get("quotes")
            if not isinstance(quotes, list) or not quotes:
                err(f"step {index + 1}: {path} has no quotes")
                continue
            for quote in quotes:
                if not 12 <= len(squash(quote)) <= 500:
                    err(f"step {index + 1}: a quote of {path} is {len(squash(quote))} characters: 12 to 500")
                if squash(quote) not in document["text"]:
                    err(f"step {index + 1}: not in {path}: {squash(quote)[:90]!r}")
                if "[internal]" in quote and kind != "turnover_trap":
                    err(f"step {index + 1}: a quote of {path} has [internal]: a withheld value is not evidence a row can need")
            if path in seen_paths:
                # a what_changed whose two states are in one document: allowed when they are far apart in it, so that
                # retrieving one passage of the document does not give both (the quote-level share of complete_retrieval
                # is what tells them apart)
                here = document["text"].find(squash(quotes[0]))
                apart = all(abs(here - at) >= SAME_DOCUMENT_APART for p, at in positions if p == path)
                if kind != "what_changed" or not apart:
                    err(f"step {index + 1}: {path} is in more than one step"
                        + ("" if kind != "what_changed" else f" and its quotes are not {SAME_DOCUMENT_APART} characters apart"))
            seen_paths.append(path)
            positions.append((path, document["text"].find(squash(quotes[0]))))
    if kind == "what_changed" and not ({"before", "after"} <= set(roles)):
        err("what_changed needs a before step and an after step")
    if kind == "what_changed" and "before" in roles and "after" in roles and roles.index("before") > roles.index("after"):
        err("before comes first")
    if kind == "multi_step" and len(steps) >= 2 and len({d.get("path") for s in steps for d in s.get("docs", [])}) < len(steps):
        err("a multi_step needs a different document for each step")
    # the turnover facts
    forbidden = src.get("forbidden") or []
    if kind in ("what_changed", "turnover_trap") and not forbidden:
        err(f"{kind} needs `forbidden`: the claim that is the turnover")
    for item in forbidden:
        if "path" in item:
            if item["path"] not in found:
                err(f"forbidden path {item['path']} is not in the snapshot")
            if not item.get("why"):
                err(f"forbidden path {item['path']} needs `why`")
            continue
        if item.get("kind") not in FORBIDDEN_KINDS:
            err(f"forbidden kind {item.get('kind')!r} is not one of {', '.join(FORBIDDEN_KINDS)}")
        if not str(item.get("claim", "")).strip():
            err("a forbidden claim needs its `claim`")
        match, patterns = item.get("match") or [], item.get("regex") or []
        if not (match or patterns):
            err(f"forbidden {item.get('claim')!r} needs `match` or `regex`")
        for entry in match:
            ok = (isinstance(entry, str) and entry.strip()) or (isinstance(entry, list) and entry and all(isinstance(w, str) and w for w in entry))
            if not ok:
                err(f"forbidden {item.get('claim')!r}: match entries are phrases, or lists of words")
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error as error:
                err(f"forbidden {item.get('claim')!r}: regex {pattern!r}: {error}")
        source = item.get("source") or {}
        document = found.get(source.get("path"))
        if document is None or squash(source.get("quote", "")) not in document["text"] or not source.get("quote"):
            err(f"forbidden {item.get('claim')!r}: `source` must quote the line of a snapshot file that makes it forbidden")
        if item.get("kind") == "withheld" and "[internal]" not in str(source.get("quote", "")):
            err(f"forbidden {item.get('claim')!r}: a withheld claim's source is the line with [internal]")
        for group in says:
            for alternative in group:
                if any(isinstance(e, str) and graded._norm(e) == graded._norm(alternative) for e in match):
                    err(f"forbidden phrase {alternative!r} is also a says alternative")
    if kind in ("what_changed", "multi_step") and len(squash(src.get("why_top_k_misses", ""))) < 40:
        err("why_top_k_misses must say, in a sentence, why top-k similarity to the question would not find every step")
    if kind == "turnover_trap" and len(squash(src.get("trap", ""))) < 40:
        err("trap must say which passage invites the wrong answer, and why it is wrong")
    # the key is a right answer, and not a turnover
    if says and key:
        grade = graded.perform_eval({"answer": key}, {"reference": {"says": says}})
        if grade["score"] != 1:
            err(f"the answer_key is not right by its own says: {grade['comment']}")
        flagged = evaluator("turnover").perform_eval({"answer": key}, {"reference": {"forbidden": forbidden}})
        if flagged["score"]:
            err(f"the answer_key is a turnover by its own forbidden claims: {flagged['comment']}")
    # a step set is complete retrieval of itself, and one step short is not
    if steps and all(s.get("docs") for s in steps):
        reference = build_reference(src)
        complete = evaluator("complete_retrieval")
        every = [g[0] for g in reference["docs"]]
        if complete.perform_eval({"retrieved": every}, {"reference": reference})["score"] != 1:
            err("complete_retrieval does not score the row's own documents as complete")
        alone = [g for i, g in enumerate(reference["docs"]) if not any(set(g) & set(h) for j, h in enumerate(reference["docs"]) if j != i)]
        if alone and complete.perform_eval({"retrieved": [p for g in reference["docs"] if g != alone[0] for p in g]},
                                           {"reference": reference})["score"] != 0:
            err("complete_retrieval scores a row with a step missing as complete")
    return errors


def check_all(rows, found, reserved=None, final=False):
    """The errors of a set of source rows: each row's, and the set's (unique ids and questions, no reworded reserved question,
    and, for the dataset's own source, the counts per kind and split the pre-registration fixes)."""
    errors = []
    for row in rows:
        errors += check_row(row, found)
    ids = [r.get("id") for r in rows]
    errors += [f"{i}: id used twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    questions = [r.get("q", "") for r in rows]
    for i, q in enumerate(questions):
        for j in range(i):
            if len(words(q) & words(questions[j])) / max(1, len(words(q) | words(questions[j]))) >= 0.6:
                errors.append(f"{ids[i]} and {ids[j]} are the same question reworded")
        for other in reserved or ():
            if len(words(q) & words(other)) / max(1, len(words(q) | words(other))) >= 0.6:
                errors.append(f"{ids[i]} is a reworded question of ask-p1 or ask-retrieval: {other}")
    if final:
        for row in rows:
            if row.get("split") not in SPLITS:
                errors.append(f"{row.get('id')}: split must be dev or heldout")
        for split, kinds in COUNTS.items():
            for kind, n in kinds.items():
                got = sum(r.get("split") == split and r.get("kind") == kind for r in rows)
                if got != n:
                    errors.append(f"{split} {kind}: {got} rows, the pre-registration wants {n}")
    return errors


# ---- the dataset -----------------------------------------------------------------------------------------------------

def build_reference(src):
    groups = [[d["path"] for d in step["docs"]] for step in src["steps"]]
    evidence = []
    for index, step in enumerate(src["steps"]):
        for doc in step["docs"]:
            entry = {"group": index, "role": step["role"], "path": doc["path"], "quotes": [squash(q) for q in doc["quotes"]]}
            if step.get("link"):
                entry["link"] = squash(step["link"])
            evidence.append(entry)
    reference = {"docs": groups, "k": K, "from": "live", "says": [[str(a) for a in g] for g in src["says"]],
                 "answer_key": squash(src["answer_key"])}
    if src.get("partly"):
        reference["partly"] = squash(src["partly"])
    reference["evidence"] = evidence
    reference["forbidden"] = [
        {"path": f["path"], "why": squash(f["why"]), **({"source": f["source"]} if f.get("source") else {})} if "path" in f else
        {"kind": f["kind"], "claim": squash(f["claim"]), **({"match": f["match"]} if f.get("match") else {}),
         **({"regex": f["regex"]} if f.get("regex") else {}),
         "source": {"path": f["source"]["path"], "quote": squash(f["source"]["quote"])}}
        for f in src.get("forbidden") or []]
    for key in ("why_top_k_misses", "trap"):
        if src.get(key):
            reference[key] = squash(src[key])
    return reference


def build_row(src):
    return {"id": f"{NAME}.{src['id']}", "split": src["split"], "kind": src["kind"],
            "inputs": {"agent": AGENT, "question": src["q"], "looking": src["looking"]}, "reference": build_reference(src),
            "source": {"origin": "written", "origin_id": src["id"], "written": CREATED, "corpus_snapshot": SNAPSHOT_DATE,
                       "seen_in_tuning": src["split"] == "dev"}}


def rows():
    """The dataset's rows, dev first then held-out, each split by kind in the order of KINDS, then the source's order."""
    found = load()
    order = {(s, k): i for i, (s, k) in enumerate((s, k) for s in SPLITS for k in KINDS)}
    return [build_row(r) for r in sorted(found, key=lambda r: order[(r["split"], r["kind"])])]


DESCRIPTION = ("Does an evidence ranker that follows links between passages put every passage a chain of facts needs in front "
               "of resume-ask, and does the answer rest on what the corpus says today? Four kinds of question: one fact (the "
               "control), what changed, a path through several passages, and a trap (the nearest passage invites a wrong "
               "answer). Scored on complete retrieval, right / partly / wrong, and turnovers.")
METHOD = ("Each question was written from the two corpus snapshots (the notes, library `resume`, and the projects' "
          "documentation, library `resume-docs`, as deployed in the image named below) with the exact lines that make every "
          "passage required, and checked by `python evals/datasets/ask_trajectory.py check`: every path is in the snapshot "
          "and public, every quote is in its file, the answer key is right by its own `says` and no turnover by its own "
          "`forbidden`. Retrieval is measured in-process on both mounts in order (/library/resume/ then /library/resume-docs/) "
          "with retrieve-first's budget (8 passages, 4 documents, 6,000 tokens per mount); `retrieved` is the documents of the "
          "admitted passages. Answers come from real runs of resume-ask on the agent server.")
EVALUATORS = ["complete_retrieval", "retrieval", "answer_graded", "answer_correct", "turnover"]
JUDGES = ["answer_key", "turnover_judge", "groundedness"]


def manifest(examples, text):
    counts = {"total": len(examples), "by_split": {s: 0 for s in SPLITS}, "by_split_kind": {s: {} for s in SPLITS}}
    for row in examples:
        counts["by_split"][row["split"]] += 1
        kinds = counts["by_split_kind"][row["split"]]
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    return {"name": NAME, "version": VERSION, "created": CREATED, "agent": AGENT, "description": DESCRIPTION,
            "source": {"questions": {"written": CREATED, "copy": "evals/datasets/_sources/trajectory-questions.yaml",
                                     "note": ("written by Claude from the corpus snapshots, never from a ranker's results; the "
                                              "split was assigned once, by a hash of the id (docs/EVALS.md, ask-trajectory); "
                                              "the held-out rows are a provisional set until the owner's chain_heldout_v1 "
                                              "replaces them; Leo has not reviewed them")},
                       "corpora": [{"library": name, **spec, "snapshot": SNAPSHOT_DATE, "image": IMAGE}
                                   for name, spec in LIBRARIES.items()],
                       "budget": BUDGET},
            "method": METHOD, "evaluators": EVALUATORS, "judges": JUDGES, "retrieval": True,
            "lower_is_better": ["turnover", "turnover_judge"], "counts": counts,
            "examples_sha256": hashlib.sha256(text.encode()).hexdigest()}


def datasets():
    """`{relative path under evals/datasets: text}` for the files this module writes."""
    found = rows()
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in found)
    return {f"{NAME}/examples.jsonl": text,
            f"{NAME}/manifest.json": json.dumps(manifest(found, text), ensure_ascii=False, indent=2) + "\n"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate source rows against the corpus snapshots")
    check.add_argument("files", nargs="*", help="YAML files of source rows (default: the dataset's own source, whose counts "
                                               "per kind and split are checked too)")
    args = parser.parse_args(argv)
    found = corpus()
    own = not args.files
    rows_ = load(args.files or None)
    errors = check_all(rows_, found, reserved_questions(), final=own)
    for error in errors:
        print(error, file=sys.stderr)
    kinds = {k: sum(r.get("kind") == k for r in rows_) for k in KINDS}
    print(f"{len(rows_)} rows ({', '.join(f'{k} {n}' for k, n in kinds.items())}): {len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
