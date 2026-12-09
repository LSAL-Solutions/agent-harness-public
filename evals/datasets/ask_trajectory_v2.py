"""ask-trajectory-v2: ask-trajectory@1 on the corpus the agent server serves.

    python evals/datasets/ask_trajectory_v2.py report    # what the rule keeps and drops: counts, and the dev rows' reasons
    python evals/datasets/ask_trajectory_v2.py check     # every row of the written v2 file is true of the served snapshot
    python evals/datasets/build.py [--check]             # writes (or checks) examples.jsonl and manifest.json

Why. ask-trajectory@1 was written against the corpus snapshots of 2026-12-08 (evals/corpora/resume-2026-12-08 and
resume-docs-2026-12-08). The agent server does not serve those: it serves the libraries `resume` and `resume-docs` its Job
`resume-library` loads, with --prune, from one resume-corpus image (live-resume's ingest.yml builds it; ci/promote.py commits its
digest to quantlay-infra). The live notes are newer than the snapshot, and the live docs leave out docs/plans/** (private) and,
since live-resume #79, the copies of evals/corpora/**. A ranker study measures what the served agent was given, so v2 is
ask-trajectory@1 restricted to what the served corpus still has.

The rule (one rule, applied to every row of v1, held-out rows included). A v1 row is kept when it passes
`ask_trajectory.check_row` against the served snapshot (evals/corpora/resume-<digest12> and resume-docs-<digest12>): every
evidence path is a public document of the snapshot, every evidence quote and every forbidden claim's source quote is in its file
(white space read as one space), and the row's other checks that read the snapshot hold (two states of a what_changed in one
document stay 2,000 characters apart, a multi_step has a different document for each step). A row that fails is dropped from
the held-out split and from v2: a held-out row is never edited, re-keyed or re-worded. A dev row that fails is dropped as well
unless it is re-keyed by hand against the new snapshot (`REKEYS`: two dev rows, whose notes were reworded since the snapshot;
the quote now says the same fact, and a claim the notes no longer make is out of the answer key). Nothing is added.
The kept rows are v1's, but for their `id` (the dataset's name in front), their `source` and those two re-keyed dev rows.

The held-out rows are processed by this module and never shown: `report` and `check` print counts for the held-out split and
the reasons only for dev rows, and build.py writes the kept held-out rows as they are.
"""

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVALS = HERE.parent
ROOT = EVALS.parent

NAME, VERSION, CREATED = "ask-trajectory-v2", "2", "2026-12-08"
DERIVED_FROM = {"dataset": "ask-trajectory", "version": "1"}
DIGEST = "sha256:54738bda4a589ebe50ffad14e6f7812201dece01ea913cc4088d8f45c8537ddc"
SHORT = DIGEST.split(":")[1][:12]
IMAGE = f"registry.local:5000/personal/resume-corpus@{DIGEST}"
LIBRARIES = {
    "resume": {"path": f"evals/corpora/resume-{SHORT}", "source": f"evals/corpora/resume-{SHORT}.SOURCE.json",
               "mount": "/library/resume/"},
    "resume-docs": {"path": f"evals/corpora/resume-docs-{SHORT}", "source": f"evals/corpora/resume-docs-{SHORT}.SOURCE.json",
                    "mount": "/library/resume-docs/"},
}
# v1 dev rows re-keyed by hand against the served snapshot, by source id: what the notes say now, for what they said then. A
# held-out row is never re-keyed (`derive` applies these to dev rows only).
REKEYS = {
    # the notes dropped "Watch the build" at /build; the case studies' section is still there, so the key says only that
    "wc-case-pages-to-one-page": {
        "answer_key": 'Those separate platform pages are gone and answer 404. The case studies are now a section of the one portfolio '
                      'page, where each platform prototypes an enterprise pattern.',
        "drop_quotes": [("/profile/this-site.md", 'At /build, "Watch the build" shows the agent harness and the platforms on it go up')],
        "links": {1: "the notes' description of what is on the site now: the case studies are one of its sections"}},
    # the notes now say "Each weekly publish is digest-pinned and attested."
    "ms-weekly-publish-sealed": {
        "quotes": [("/work/cases.md", "Weekly publishes that are digest-pinned and attested.",
                    "Each weekly publish is digest-pinned and attested.")]},
}
REKEYED = tuple(REKEYS)
V1 = HERE / "ask-trajectory"


def trajectory():
    """The ask-trajectory module (evals/datasets/ask_trajectory.py), loaded by path."""
    spec = importlib.util.spec_from_file_location("ask_trajectory_v1", HERE / "ask_trajectory.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def v1_rows():
    return [json.loads(line) for line in (V1 / "examples.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


def v1_manifest():
    return json.loads((V1 / "manifest.json").read_text(encoding="utf-8"))


def source_of(row):
    """A dataset row back as the source row `ask_trajectory.check_row` reads."""
    reference = row["reference"]
    steps = []
    for index in range(len(reference["docs"])):
        entries = [e for e in reference["evidence"] if e["group"] == index]
        link = next((e["link"] for e in entries if e.get("link")), None)
        steps.append({"role": entries[0]["role"], **({"link": link} if link else {}),
                      "docs": [{"path": e["path"], "quotes": e["quotes"]} for e in entries]})
    return {"id": row["source"]["origin_id"], "kind": row["kind"], "split": row["split"], "looking": row["inputs"]["looking"],
            "q": row["inputs"]["question"], "answer_key": reference["answer_key"], "says": reference["says"], "steps": steps,
            "forbidden": reference["forbidden"],
            **{k: reference[k] for k in ("partly", "why_top_k_misses", "trap") if reference.get(k)}}


def rekeyed(row):
    """A dev row with its `REKEYS` patch applied (a copy); any other row as it is. A held-out row is never patched."""
    patch = REKEYS.get(row["source"]["origin_id"])
    if not patch or row["split"] != "dev":
        return row
    row = json.loads(json.dumps(row))
    reference = row["reference"]
    if "answer_key" in patch:
        reference["answer_key"] = patch["answer_key"]
    for path, old in patch.get("drop_quotes", ()):
        for entry in reference["evidence"]:
            if entry["path"] == path:
                entry["quotes"] = [q for q in entry["quotes"] if q != old]
    for path, old, new in patch.get("quotes", ()):
        for entry in reference["evidence"]:
            if entry["path"] == path:
                entry["quotes"] = [new if q == old else q for q in entry["quotes"]]
    for group, link in patch.get("links", {}).items():
        for entry in reference["evidence"]:
            if entry["group"] == group and entry.get("link"):
                entry["link"] = link
    row["source"] = {**row["source"], "rekeyed": True}
    return row


def errors_of(row, found, module=None):
    """The errors of one v1 row against the served snapshot (none when it is kept)."""
    return (module or trajectory()).check_row(source_of(row), found)


def derive(rows=None, found=None, module=None):
    """`(kept v1 rows, {split: {kind: {"v1": n, "kept": n, "dropped": n}}}, {dev row id: its errors})`."""
    module = module or trajectory()
    found = found if found is not None else module.corpus(LIBRARIES)
    kept, counts, dev_errors = [], {s: {k: {"v1": 0, "kept": 0, "dropped": 0, "rekeyed": 0} for k in module.KINDS} for s in module.SPLITS}, {}
    for row in rows if rows is not None else v1_rows():
        original, row = row, rekeyed(row)
        errors = errors_of(row, found, module)
        cell = counts[original["split"]][original["kind"]]
        cell["v1"] += 1
        if errors:
            cell["dropped"] += 1
            if original["split"] == "dev":
                dev_errors[original["id"]] = errors
        else:
            cell["kept"] += 1
            cell["rekeyed"] += bool(row["source"].get("rekeyed"))
            kept.append(row)
    return kept, counts, dev_errors


def build_row(row):
    """A kept v1 row as a v2 row: the same inputs and reference, the dataset's name in its id, and where it came from."""
    origin = row["source"]
    return {"id": f"{NAME}.{row['id'].split('.', 1)[1]}", "split": row["split"], "kind": row["kind"], "inputs": row["inputs"],
            "reference": row["reference"],
            "source": {"origin": "ask-trajectory@1", "origin_id": origin["origin_id"], "written": origin["written"],
                       "corpus_snapshot": SHORT, "seen_in_tuning": row["split"] == "dev",
                       "derived_from": f"ask-trajectory@1:{row['id'].split('.', 1)[1]}", **({"rekeyed": True} if origin.get("rekeyed") else {})}}


def rows():
    kept, _, _ = derive()
    return [build_row(r) for r in kept]


DESCRIPTION = ("ask-trajectory@1 on the corpus the agent server serves: the v1 rows whose evidence the served libraries still have, "
               "unchanged. Does an evidence ranker that follows links between passages put every passage a chain of facts needs in "
               "front of resume-ask, and does the answer rest on what the corpus says today? Four kinds: one fact (the control), "
               "what changed, a path through several passages, and a trap. Scored on complete retrieval, right / partly / wrong, "
               "and turnovers.")
RULE = ("A v1 row is kept when it passes ask_trajectory.check_row against the served snapshot: every evidence path is a public "
        "document of it, every evidence quote and every forbidden claim's source quote is in its file, and the checks that read "
        "the snapshot hold. A row that fails is dropped: held-out rows are never edited or re-keyed; a dev row is dropped unless "
        "re-keyed by hand (two are, each noted in its source). Nothing is added. Kept rows are v1's rows, with the dataset's name in the id.")


def manifest(examples, text, counts):
    v1 = v1_manifest()
    by_split = {s: sum(r["split"] == s for r in examples) for s in ("dev", "heldout")}
    by_kind = {s: {k: sum(r["split"] == s and r["kind"] == k for r in examples) for k in counts[s]} for s in counts}
    return {"name": NAME, "version": VERSION, "created": CREATED, "agent": v1["agent"], "description": DESCRIPTION,
            "source": {"derived_from": {**DERIVED_FROM, "examples_sha256": v1["examples_sha256"]},
                       "derivation": {"rule": RULE, "counts": counts, "rekeyed_dev_rows": [f"ask-trajectory.{i}" for i in REKEYED]},
                       "questions": v1["source"]["questions"],
                       "corpora": [{"library": name, **spec, "snapshot": SHORT, "image": IMAGE} for name, spec in LIBRARIES.items()],
                       "budget": v1["source"]["budget"]},
            "method": ("Each question is an ask-trajectory@1 question, written from the 2026-12-08 snapshot and never from a "
                       "ranker's results, kept here when `ask_trajectory.check_row` finds its evidence in the served snapshot "
                       "(the rule is in `source.derivation`). Retrieval is measured in-process on both served libraries in order "
                       "(/library/resume/ then /library/resume-docs/) with retrieve-first's budget (8 passages, 4 documents, "
                       "6,000 tokens per mount); `retrieved` is the documents of the admitted passages. Answers come from real "
                       "runs of resume-ask on the agent server, which serves the image named in `source.corpora`."),
            "evaluators": v1["evaluators"], "judges": v1["judges"], "retrieval": True, "lower_is_better": v1["lower_is_better"],
            "counts": {"total": len(examples), "by_split": by_split, "by_split_kind": by_kind},
            "examples_sha256": hashlib.sha256(text.encode()).hexdigest()}


def datasets():
    """`{relative path under evals/datasets: text}` for the files this module writes."""
    kept, counts, _ = derive()
    examples = [build_row(r) for r in kept]
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in examples)
    return {f"{NAME}/examples.jsonl": text,
            f"{NAME}/manifest.json": json.dumps(manifest(examples, text, counts), ensure_ascii=False, indent=2) + "\n"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("report", "check"))
    args = parser.parse_args(argv)
    module = trajectory()
    found = module.corpus(LIBRARIES)
    if args.command == "report":
        kept, counts, dev_errors = derive(found=found, module=module)
        for split in module.SPLITS:
            print(split + ": " + ", ".join(f"{k} {c['kept']}/{c['v1']}" for k, c in counts[split].items())
                  + f"  (kept of v1; {sum(c['kept'] for c in counts[split].values())} of {sum(c['v1'] for c in counts[split].values())})")
        for rid, errors in dev_errors.items():        # dev rows only: held-out reasons are never printed
            print(f"dropped dev row {rid}:")
            for error in errors:
                print(f"    {error}")
        return 0
    bad = {"dev": 0, "heldout": 0}
    written = [json.loads(line) for line in (HERE / NAME / "examples.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    for row in written:
        origin = {**row, "id": f"ask-trajectory.{row['id'].split('.', 1)[1]}"}
        errors = errors_of(origin, found, module)
        if errors:
            bad[row["split"]] += 1
            if row["split"] == "dev":
                print("\n".join(errors), file=sys.stderr)
    print(f"{len(written)} rows ({sum(r['split'] == 'dev' for r in written)} dev, {sum(r['split'] == 'heldout' for r in written)} held-out): "
          f"{bad['dev']} dev and {bad['heldout']} held-out rows fail the served snapshot")
    return 1 if any(bad.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
