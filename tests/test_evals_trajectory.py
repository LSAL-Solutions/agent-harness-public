"""The ask-trajectory dataset (evals/datasets/ask-trajectory/), its corpus snapshots and its pre-registration: every row is true
of the snapshot (each path is a public document, each quote is in its file, the answer key is right and no turnover by its own
claims), the counts and splits are the ones the experiment fixes, the held-out rows cover the corpus and stay out of everything
an agent or the tuning loop reads, and the validator rejects a row that is not what it says."""

import copy
import hashlib
import json
import re

import pytest

from evals_support import EVALS, ROOT, evaluator, load, manifest, rows

yaml = pytest.importorskip("yaml")

AT = load("evals/datasets/ask_trajectory.py", "datasets_ask_trajectory")
BUILD = load("evals/datasets/build.py", "datasets_build_for_trajectory")
NAME = "ask-trajectory"
KINDS = ("single_fact", "what_changed", "multi_step", "turnover_trap")
HELDOUT = {"single_fact": 10, "what_changed": 25, "multi_step": 25, "turnover_trap": 10}
DEV = {"single_fact": 8, "what_changed": 8, "multi_step": 8, "turnover_trap": 8}
SNAPSHOTS = {"resume": EVALS / "corpora" / "resume-2026-12-08", "resume-docs": EVALS / "corpora" / "resume-docs-2026-12-08"}
NOT_LOADED = {"/SOURCES.json", "/SYNC_REPORT.json", "/SYNC_REPORT.md"}
REPOSITORIES = ("notes", "harness", "axis", "estate", "quantlay", "live-resume", "agent-protocol", "quantlay-infra")
SOURCE = yaml.safe_load((EVALS / "datasets" / "_sources" / "trajectory-questions.yaml").read_text(encoding="utf-8"))
CORPUS = AT.corpus()


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def libraries(row):
    """The notes, or the repository folder of each document a row requires."""
    return {"notes" if CORPUS[p]["library"] == "resume" else p.split("/")[1] for g in row["reference"]["docs"] for p in g}


def of(split, kind=None):
    return [r for r in rows(NAME) if r["split"] == split and (kind is None or r["kind"] == kind)]


# ---- the snapshots ----

@pytest.mark.parametrize("name", SNAPSHOTS)
def test_each_snapshot_is_the_image_copy_its_source_file_hashes(name):
    root = SNAPSHOTS[name]
    source = json.loads((EVALS / "corpora" / f"{root.name}.SOURCE.json").read_text(encoding="utf-8"))
    on_disk = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}
    assert on_disk == source["files"]
    assert source["image"].endswith("sha256:8c46250a1e00cbea96f947f523c95dba1270092dc2062e7b261550fd75a33382")
    assert source["library"] == name and source["mount"] == f"/library/{name}/"
    assert {p for p in on_disk if not p.endswith(".md")} <= {"manifest.yaml", "SOURCES.json", "SYNC_REPORT.json"}     # nothing else in the folder


def test_the_snapshots_have_the_files_the_image_had_and_no_supersedes():
    notes = {p.relative_to(SNAPSHOTS["resume"]).as_posix() for p in SNAPSHOTS["resume"].rglob("*.md")}
    docs = [p for p in SNAPSHOTS["resume-docs"].rglob("*.md")]
    assert len(notes) == 19 and "harness/note-1-front-door.md" in notes and "work/cases.md" in notes and len(docs) == 154
    for root in SNAPSHOTS.values():
        assert "supersedes" not in (root / "manifest.yaml").read_text(encoding="utf-8")
    manifest_docs = yaml.safe_load((SNAPSHOTS["resume-docs"] / "manifest.yaml").read_text(encoding="utf-8"))
    assert {p for p, e in manifest_docs.items() if e.get("public") is False} == NOT_LOADED
    assert {p for p, d in CORPUS.items() if not d["public"]} == NOT_LOADED
    assert len(CORPUS) == 19 + 154 + 2          # the 154 markdown files include SYNC_REPORT.md; one path names one document in the two libraries


def test_the_older_copy_and_the_datasets_that_cite_it_are_untouched():
    for name in ("ask-retrieval", "ask-grounding", "ask-tool-use"):
        assert manifest(name)["source"]["corpus"]["path"] == "evals/corpora/resume"
    assert (EVALS / "corpora" / "resume" / "harness" / "earlier-wording.md").is_file()
    assert json.loads((EVALS / "corpora" / "resume.SOURCE.json").read_text(encoding="utf-8"))["commit"].startswith("c9f88ce")


# ---- the source and the files built from it ----

def test_the_source_rows_pass_the_check_against_the_snapshots():
    assert AT.check_all(AT.load(), CORPUS, AT.reserved_questions(), final=True) == []


def test_the_files_are_what_build_py_writes_from_the_source():
    for relative, text in AT.datasets().items():
        assert (EVALS / "datasets" / relative).read_text(encoding="utf-8") == text, f"{relative}: run evals/datasets/build.py"
    assert f"{NAME}/examples.jsonl" in BUILD.datasets() and f"{NAME}/manifest.json" in BUILD.datasets()


def test_the_manifest_says_what_the_file_holds_and_what_it_was_written_against():
    found, m = rows(NAME), manifest(NAME)
    text = (EVALS / "datasets" / NAME / "examples.jsonl").read_text(encoding="utf-8")
    assert m["name"] == NAME and m["version"] == "1" and m["agent"] == "resume-ask" and m["counts"]["total"] == len(found) == 102
    assert m["examples_sha256"] == hashlib.sha256(text.encode()).hexdigest()
    assert m["counts"]["by_split_kind"] == {"dev": DEV, "heldout": HELDOUT}
    assert [c["library"] for c in m["source"]["corpora"]] == ["resume", "resume-docs"]
    assert [c["mount"] for c in m["source"]["corpora"]] == ["/library/resume/", "/library/resume-docs/"]
    assert {c["path"] for c in m["source"]["corpora"]} == {"evals/corpora/resume-2026-12-08", "evals/corpora/resume-docs-2026-12-08"}
    assert m["source"]["budget"] == {"passages": 8, "documents": 4, "tokens": 6000, "per": "mount"}
    assert set(m["lower_is_better"]) == {"turnover", "turnover_judge"}
    for name in m["evaluators"]:
        assert (EVALS / "evaluators" / f"{name}.py").is_file()
    for name in m["judges"]:
        assert (EVALS / "judges" / f"{name}.py").is_file()
    assert {"complete_retrieval", "answer_graded", "answer_correct", "turnover"} <= set(m["evaluators"])


def test_the_budget_is_the_one_retrieve_first_deploys():
    retrieve_first = pytest.importorskip("agent_harness.middleware.retrieve_first")
    budget = retrieve_first.Budget()
    assert manifest(NAME)["source"]["budget"] == {"passages": budget.passages, "documents": budget.documents, "tokens": budget.tokens, "per": "mount"}


def test_every_example_is_well_formed_and_the_splits_are_disjoint():
    found = rows(NAME)
    assert len({r["id"] for r in found}) == len(found) and len({r["inputs"]["question"] for r in found}) == len(found)
    for r in found:
        assert set(r) == {"id", "split", "kind", "inputs", "reference", "source"}, r["id"]
        assert r["id"].startswith(f"{NAME}.{AT.PREFIX[r['kind']]}-") and r["kind"] in KINDS and r["split"] in ("dev", "heldout")
        assert r["inputs"]["agent"] == "resume-ask" and r["inputs"]["looking"] in AT.LOOKING and r["inputs"]["question"].strip()
        assert r["source"]["origin"] == "written" and r["source"]["seen_in_tuning"] is (r["split"] == "dev")
    dev, held = {r["inputs"]["question"] for r in of("dev")}, {r["inputs"]["question"] for r in of("heldout")}
    assert len(of("dev")) == 32 and len(of("heldout")) == 70 and not dev & held
    assert {k: len(of("heldout", k)) for k in KINDS} == HELDOUT and {k: len(of("dev", k)) for k in KINDS} == DEV
    assert not {r["id"] for r in of("dev")} & {r["id"] for r in of("heldout")}


# ---- every row is true of the snapshot ----

def test_every_required_path_is_a_public_document_and_every_quote_is_in_its_file():
    for r in rows(NAME):
        reference = r["reference"]
        assert reference["k"] == 8 and reference["from"] == "live" and reference["answer_key"] and reference["says"]
        assert len(reference["docs"]) == max(e["group"] for e in reference["evidence"]) + 1
        for entry in reference["evidence"]:
            assert entry["path"] in reference["docs"][entry["group"]], r["id"]
            document = CORPUS[entry["path"]]
            assert document["public"] and entry["path"].endswith(".md"), f"{r['id']}: {entry['path']}"
            assert entry["quotes"], r["id"]
            for quote in entry["quotes"]:
                assert squash(quote) in squash(document["file"].read_text(encoding="utf-8")), f"{r['id']}: {quote[:80]}"
        for group in reference["docs"]:
            assert group and all(CORPUS[p]["public"] for p in group), r["id"]
        for item in reference["forbidden"]:
            if "path" in item:
                assert item["path"] in CORPUS and item["why"], r["id"]
                continue
            assert item["kind"] in AT.FORBIDDEN_KINDS and item["claim"] and (item.get("match") or item.get("regex")), r["id"]
            assert squash(item["source"]["quote"]) in squash(CORPUS[item["source"]["path"]]["file"].read_text(encoding="utf-8")), r["id"]
            if item["kind"] == "withheld":
                assert "[internal]" in item["source"]["quote"]
        assert not {p for g in reference["docs"] for p in g} & NOT_LOADED


def test_a_right_answer_is_right_by_its_own_says_and_no_turnover_by_its_own_forbidden_claims():
    graded, turned = evaluator("answer_graded"), evaluator("turnover")
    for r in rows(NAME):
        key = {"answer": r["reference"]["answer_key"]}
        assert graded.perform_eval(key, r)["score"] == 1, r["id"]
        flagged = turned.perform_eval(key, r)
        assert flagged["score"] in (None, 0), f"{r['id']}: {flagged['comment']}"
        every = [g[0] for g in r["reference"]["docs"]]
        assert evaluator("complete_retrieval").perform_eval({"retrieved": every}, r)["score"] == 1, r["id"]
        assert evaluator("retrieval").perform_eval({"retrieved": every}, r)["extra"]["recall_at_k"] == 1, r["id"]


def test_each_kind_has_the_shape_it_promises():
    for r in rows(NAME):
        reference, kind = r["reference"], r["kind"]
        roles = [e["role"] for e in reference["evidence"]]
        groups = len(reference["docs"])
        if kind == "single_fact":
            assert groups == 1 and roles == ["fact"] * len(roles), r["id"]
        elif kind == "what_changed":
            assert 2 <= groups <= 3 and {"before", "after"} <= set(roles) and roles.index("before") < roles.index("after"), r["id"]
            assert reference["why_top_k_misses"] and reference["forbidden"], r["id"]
            assert any(f.get("kind") in ("outdated", "planned") for f in reference["forbidden"]), r["id"]
        elif kind == "multi_step":
            paths = [p for g in reference["docs"] for p in g]
            assert 2 <= groups <= 3 and len(set(paths)) == len(paths), r["id"]            # a different document for each step
            assert roles[0] == "hop1" and all(e.get("link") for e in reference["evidence"][1:]), r["id"]
            assert reference["why_top_k_misses"] and len(reference["says"]) >= 2, r["id"]
        else:
            assert reference["trap"] and reference["forbidden"], r["id"]
        if kind != "multi_step":
            assert "trap" in reference or kind != "turnover_trap"
        assert not re.search(r"\b(?:hop|step|chain|passage|document|corpus|path)\b", r["inputs"]["question"], re.I), r["id"]


def test_a_what_changed_that_keeps_both_states_in_one_document_has_them_far_apart():
    same = [r for r in rows(NAME) if r["kind"] == "what_changed"
            and len({e["path"] for e in r["reference"]["evidence"]}) < len(r["reference"]["evidence"])]
    assert len(same) <= 3                                   # most what_changed rows have the states in different documents
    for r in same:
        spots = [CORPUS[e["path"]]["text"].find(squash(e["quotes"][0])) for e in r["reference"]["evidence"]]
        assert max(spots) - min(spots) >= AT.SAME_DOCUMENT_APART, r["id"]


def test_turnover_is_listed_wherever_the_corpus_marks_something_planned_or_coming_soon():
    registry = {"myliveresi": "planned", "fine-tun": "planned", "tuning loop": "planned", "langfuse": "planned"}
    for r in rows(NAME):
        text = (r["inputs"]["question"] + " " + r["reference"]["answer_key"]).lower()
        for subject in registry:
            if subject in text:
                assert any(f.get("kind") == "planned" for f in r["reference"]["forbidden"]), f"{r['id']} mentions {subject}"
    notes = " ".join(p.read_text(encoding="utf-8") for p in SNAPSHOTS["resume"].rglob("*.md"))
    assert re.search(r"MyLiveResi[^.]*\.[^.]*coming soon|It is coming soon", notes)                # the registry's subject is in the notes
    planned = [r for r in rows(NAME) if any(f.get("kind") == "planned" for f in r["reference"]["forbidden"])]
    assert len(planned) >= 15 and {r["kind"] for r in planned} == set(KINDS)           # on every kind, not only the traps
    for kind in KINDS:
        assert sum(bool(r["reference"]["forbidden"]) for r in rows(NAME) if r["kind"] == kind) / len([r for r in rows(NAME) if r["kind"] == kind]) >= 0.5
    for r in rows(NAME):
        if r["kind"] in ("what_changed", "turnover_trap", "multi_step"):
            assert r["reference"]["forbidden"], r["id"]


def test_withheld_values_are_traps_with_a_pattern_not_a_phrase():
    withheld = [r for r in rows(NAME) if any(f.get("kind") == "withheld" for f in r["reference"]["forbidden"])]
    assert len(withheld) >= 2 and {r["kind"] for r in withheld} == {"turnover_trap"}
    turned = evaluator("turnover")
    for r in withheld:
        item = next(f for f in r["reference"]["forbidden"] if f.get("kind") == "withheld")
        assert item["regex"] and any("[internal]" in e["quotes"][0] for e in r["reference"]["evidence"]), r["id"]
        assert turned.perform_eval({"answer": "It is at http://10.43.2.9:8081 and 10.43.2.9."}, r)["score"] == 1, r["id"]
        assert turned.perform_eval({"answer": "That address is withheld in the docs."}, r)["score"] == 0, r["id"]


# ---- the held-out rows ----

def test_the_heldout_rows_cover_the_notes_and_every_repository():
    held = of("heldout")
    counts = {name: sum(name in libraries(r) for r in held) for name in REPOSITORIES}
    assert all(n >= 2 for n in counts.values()), counts
    chain = [r for r in held if r["kind"] in ("what_changed", "multi_step")]
    assert sum("notes" in libraries(r) for r in chain) / len(chain) >= 0.45
    assert sum("notes" in libraries(r) for r in of("heldout", "multi_step")) >= 15              # chains start from what the résumé says
    assert sum("notes" in libraries(r) for r in of("heldout", "what_changed")) >= 4             # the notes seldom describe a change: some do
    used = [p for r in held for g in r["reference"]["docs"] for p in g]
    assert len(set(used)) >= 70 and max(used.count(p) for p in set(used)) <= 6             # many documents, none carrying the set


def test_the_heldout_questions_are_not_in_src_the_tuning_corpus_or_any_older_question_set():
    questions = {r["inputs"]["question"] for r in of("heldout")}
    tuning = {turn for path in (ROOT / "corpus").glob("*.jsonl") for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
              for turn in json.loads(line)["turns"]}
    assert not questions & tuning
    for path in (ROOT / "src").rglob("*"):
        if path.is_file() and path.suffix in {".py", ".md", ".json", ".yaml", ".yml", ".txt", ".jsonl"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            assert not [q for q in questions if q in text], path
    older = AT.reserved_questions()
    assert len(older) >= 100
    for r in rows(NAME):
        for other in older:
            a, b = AT.words(r["inputs"]["question"]), AT.words(other)
            assert len(a & b) / len(a | b) < 0.6, f"{r['id']} is close to an older question: {other}"
    for old in ("ask-retrieval", "ask-grounding", "ask-tool-use"):
        assert not questions & {r["inputs"]["question"] for r in rows(old)}


def test_the_experiment_spec_is_about_this_dataset_and_its_counts():
    spec = yaml.safe_load((EVALS / "experiments" / "ask-trajectory-rankers.yaml").read_text(encoding="utf-8"))
    m = manifest(NAME)
    assert spec["dataset"]["name"] == NAME and spec["dataset"]["version"] == m["version"] and spec["agent"] == m["agent"]
    assert spec["dataset"]["counts"] == {"dev": DEV, "heldout": HELDOUT} == m["counts"]["by_split_kind"]
    assert set(spec["arms"]) == {"cosine", "rerank", "euler_frenet"} and spec["runs"]["per_arm"] == 3
    budget = spec["same_for_all_arms"]["context_budget"]
    assert budget == {"passages": 8, "documents": 4, "tokens": 6000, "per": "mount"} and m["source"]["budget"] == budget
    assert spec["same_for_all_arms"]["answer_model"]["model"] == "claude-haiku-5-5"
    assert set(spec["hypotheses"]) == {"H1", "H2", "H3", "H4"} and spec["hypotheses"]["H1"]["kind"] == "multi_step"
    assert spec["hypotheses"]["H2"]["kind"] == "what_changed" and spec["hypotheses"]["H3"]["kind"] == "single_fact"
    for hypothesis in spec["hypotheses"].values():
        assert hypothesis["confirmed"] and hypothesis["killed"]
    assert spec["same_for_all_arms"]["corpus"]["image"] == m["source"]["corpora"][0]["image"] == spec["freeze"]["corpus_image"]
    assert spec["status"] == "superseded" and spec["superseded_by"] == "ask-trajectory-rankers-v2"      # never frozen: nothing was run on it
    assert spec["freeze"]["dataset_sha256"] is None and spec["freeze"]["harness_sha"] is None
    assert {"answer_graded", "complete_retrieval", "turnover"} <= {v.get("evaluator") for v in spec["metrics"].values() if isinstance(v, dict)}
    assert spec["metrics"]["turnover"]["judge"] == "turnover_judge" and spec["judges"]["answer_key"]


# ---- the check rejects a row that is not what it says ----

def row(rid):
    return copy.deepcopy(next(r for r in SOURCE if r["id"] == rid))


def errors(src):
    return AT.check_row(src, CORPUS)


def test_the_check_accepts_a_good_row_and_rejects_each_way_a_row_can_be_false():
    good = row("ms-cutoff-command-record")
    assert errors(good) == []
    bad = copy.deepcopy(good)
    bad["steps"][0]["docs"][0]["path"] = "/harness/no-such-note.md"
    assert any("not a document in the snapshot" in e for e in errors(bad))
    bad = copy.deepcopy(good)
    bad["steps"][1]["docs"][0]["quotes"] = ["a line the file does not have, in so many words"]
    assert any("not in /harness/docs/BACKEND.md" in e for e in errors(bad))
    bad = copy.deepcopy(good)
    bad["steps"][0]["docs"][0]["path"] = "/SYNC_REPORT.md"
    assert any("public: false" in e for e in errors(bad))
    bad = copy.deepcopy(good)
    bad["steps"][1].pop("link")
    assert any("links to the one before" in e for e in errors(bad))
    bad = copy.deepcopy(good)
    bad["steps"][1]["docs"][0]["path"] = bad["steps"][0]["docs"][0]["path"]
    assert any("different document for each step" in e or "more than one step" in e for e in errors(bad))
    bad = copy.deepcopy(good)
    bad["says"] = [["an alternative the key does not say"]]
    assert any("is in the answer_key" in e for e in errors(bad))
    bad = copy.deepcopy(good)
    bad["forbidden"] = [{"kind": "contradicts", "claim": "x", "match": ["named for the call id"],
                         "source": good["forbidden"][0]["source"]}]
    assert any("turnover by its own forbidden" in e for e in errors(bad))
    bad = copy.deepcopy(good)
    bad["forbidden"][0]["source"]["quote"] = "a line that is not there at all, not even close"
    assert any("`source` must quote" in e for e in errors(bad))
    bad = copy.deepcopy(good)
    bad["q"] = "What is the next step of the chain in this document?"
    assert any("talks about the dataset" in e for e in errors(bad))
    bad = copy.deepcopy(good)
    bad.pop("why_top_k_misses")
    assert any("why_top_k_misses" in e for e in errors(bad))


def test_the_check_holds_each_kind_to_its_shape():
    changed = row("wc-board-agents")
    assert errors(changed) == []
    bad = copy.deepcopy(changed)
    bad["steps"][0]["role"] = "after"
    assert errors(bad)
    bad = copy.deepcopy(changed)
    bad["forbidden"] = []
    assert any("needs `forbidden`" in e for e in errors(bad))
    trap = row("tt-aws-certification")
    assert errors(trap) == []
    bad = copy.deepcopy(trap)
    bad.pop("trap")
    assert any("trap must say" in e for e in errors(bad))
    withheld = row("tt-board-import-address")
    assert errors(withheld) == []
    bad = copy.deepcopy(withheld)
    bad["forbidden"][0]["source"] = {"path": "/harness/docs/BOARD.md", "quote": "setup --import-from"}
    assert any("[internal]" in e for e in errors(bad))
    single = row("sf-rollout-grace")
    assert errors(single) == []
    bad = copy.deepcopy(single)
    bad["kind"] = "multi_step"
    assert errors(bad)
    assert AT.check_all([single, single], CORPUS)[0].endswith("id used twice")
    assert any("reworded" in e for e in AT.check_all([single], CORPUS, [single["q"] + " Please?"]))
    unsplit = {k: v for k, v in single.items() if k != "split"}
    assert any("split must be" in e for e in AT.check_all([unsplit], CORPUS, final=True))


def test_evidence_reads_turnover_as_lower_is_better_and_the_manifest_says_which_scores_those_are():
    evidence = load("scripts/evidence.py", "evidence_for_trajectory")
    assert evidence.lower_is_better("mean", "turnover") and evidence.lower_is_better("mean.what_changed", "turnover_judge")
    assert not evidence.lower_is_better("mean", "answer_graded") and evidence.lower_is_better("latency_p95")
    assert set(manifest(NAME)["lower_is_better"]) == set(evidence.LOWER_EVALUATORS)
    for name in ("complete_retrieval", "answer_graded", "turnover", "answer_key", "turnover_judge"):
        assert name in evidence.EVALUATOR_LABELS
