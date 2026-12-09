"""The eval datasets (evals/datasets/): the manifests say what the files hold, the held-out split has stayed apart from
everything that was tuned on, every held-out question is answered by the corpus text, and nothing under evals/ reaches an
agent at run time."""

import hashlib
import json
import re

import pytest

from evals_support import DATASETS, EVALS, ROOT, evaluator, load, manifest, rows

yaml = pytest.importorskip("yaml")

BUILD = load("evals/datasets/build.py", "datasets_build")
KINDS = {"ask-retrieval": {"single", "multi", "history"}, "ask-grounding": {"number", "name", "decline"},
         "ask-tool-use": {"current", "history", "dead-end"}, "gtm-tasks": {"lead-reply", "estimate", "follow-up", "decline"}}
FIELDS = {"id", "split", "kind", "inputs", "reference", "source"}
CORPUS = EVALS / "corpora" / "resume"
ASK_P1 = yaml.safe_load((EVALS / "datasets" / "_sources" / "ask-p1-questions.yaml").read_text(encoding="utf-8"))
HELDOUT = yaml.safe_load((EVALS / "datasets" / "_sources" / "heldout-questions.yaml").read_text(encoding="utf-8"))
ANSWERS = [d for d in DATASETS if d not in ("gtm-tasks", "ask-trajectory")]      # ask-trajectory has its own tests (test_evals_trajectory.py)


def corpus_text(paths):
    return "\n".join((CORPUS / p.lstrip("/")).read_text(encoding="utf-8") for p in paths)


def words(text):
    return set(re.findall(r"[a-z0-9']+", text.lower()))


# ---- the manifests match the files ----

@pytest.mark.parametrize("name", DATASETS)
def test_the_manifest_says_what_the_file_holds(name):
    found, m = rows(name), manifest(name)
    text = (EVALS / "datasets" / name / "examples.jsonl").read_text(encoding="utf-8")
    assert m["name"] == name and m["version"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", m["created"])
    assert m["counts"]["total"] == len(found)
    assert m["examples_sha256"] == hashlib.sha256(text.encode()).hexdigest()
    for split in ("dev", "heldout"):
        here = [r for r in found if r["split"] == split]
        assert m["counts"]["by_split"][split] == len(here)
        kinds = {}
        for r in here:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        assert m["counts"]["by_split_kind"][split] == kinds


@pytest.mark.parametrize("name", ANSWERS)
def test_the_manifest_names_its_source_commit_and_method(name):
    m = manifest(name)
    assert m["source"]["questions"]["commit"] == "c9f88ce813d96cd5b37129376c43ada4a8169a79"
    assert m["source"]["corpus"]["commit"] == m["source"]["questions"]["commit"]
    assert m["method"] and m["description"] and m["agent"] == "resume-ask"
    for evaluator_name in m["evaluators"]:
        assert (EVALS / "evaluators" / f"{evaluator_name}.py").is_file()
    for judge_name in m["judges"]:
        assert (EVALS / "judges" / f"{judge_name}.py").is_file()


def test_the_files_are_what_build_py_writes_from_the_sources():
    for relative, text in BUILD.datasets().items():
        assert (EVALS / "datasets" / relative).read_text(encoding="utf-8") == text, f"{relative}: run evals/datasets/build.py"


def test_the_corpus_copy_is_the_one_the_manifests_cite():
    source = json.loads((EVALS / "corpora" / "resume.SOURCE.json").read_text(encoding="utf-8"))
    assert source["commit"] == BUILD.COMMIT
    on_disk = {p.relative_to(CORPUS).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
               for p in CORPUS.rglob("*") if p.is_file()}
    assert on_disk == source["files"]          # the copy is unchanged, and holds nothing the live corpus doesn't
    assert set(on_disk) == {"manifest.yaml", "axis/case.md", "estate/case.md", "harness/architecture.md", "harness/case.md",
                            "harness/earlier-wording.md", "profile/about.md", "profile/this-site.md", "quantlay/case.md",
                            "resi/case.md"}


# ---- the rows are well formed ----

@pytest.mark.parametrize("name", ANSWERS)
def test_every_example_is_well_formed(name):
    found = rows(name)
    assert len({r["id"] for r in found}) == len(found)
    for r in found:
        assert set(r) == FIELDS, r["id"]
        assert r["id"].startswith(f"{name}.") and r["split"] in ("dev", "heldout") and r["kind"] in KINDS[name]
        assert r["inputs"]["agent"] == "resume-ask" and r["inputs"]["question"].strip() and r["inputs"]["looking"].strip()
        assert isinstance(r["reference"], dict) and r["reference"]
        assert isinstance(r["source"]["seen_in_tuning"], bool) and r["source"]["origin"]


def test_the_gtm_dataset_waits_for_data_and_has_no_rows():
    assert rows("gtm-tasks") == []
    m = manifest("gtm-tasks")
    assert m["counts"]["total"] == 0 and m["source"]["status"] == "waiting" and m["version"] == "0"
    schema = json.loads((EVALS / "datasets" / "gtm-tasks" / "schema.json").read_text(encoding="utf-8"))
    assert schema["required"] == ["id", "split", "kind", "inputs", "reference", "source"]
    assert "no row is invented" in (EVALS / "datasets" / "gtm-tasks" / "README.md").read_text(encoding="utf-8")


# ---- the split ----

@pytest.mark.parametrize("name", ANSWERS)
def test_seen_data_is_dev_and_only_unseen_data_is_heldout(name):
    for r in rows(name):
        assert (r["split"] == "heldout") == (r["source"]["seen_in_tuning"] is False), r["id"]


def test_all_sixty_ask_p1_questions_are_dev_wherever_they_appear():
    assert len(ASK_P1) == 60
    seen = {q["q"] for q in ASK_P1}
    for name in ANSWERS:
        for r in rows(name):
            if r["source"]["origin"] == "ask-p1":
                assert r["split"] == "dev" and r["source"]["seen_in_tuning"] is True
                assert r["inputs"]["question"] in seen
            elif r["inputs"]["question"] in seen:
                pytest.fail(f"{r['id']} is an ask-p1 question that is not marked as one")
    assert {r["source"]["origin_id"] for r in rows("ask-retrieval") if r["source"]["origin"] == "ask-p1"} == {
        q["id"] for q in ASK_P1 if q["kind"] != "unanswerable"}


def test_a_question_is_in_one_split_across_every_dataset_and_heldout_ids_are_never_dev():
    split_of = {}
    for name in ANSWERS:
        for r in rows(name):
            assert split_of.setdefault(r["inputs"]["question"], r["split"]) == r["split"], r["inputs"]["question"]
    heldout_ids = {r["source"]["origin_id"] for name in ANSWERS for r in rows(name) if r["split"] == "heldout"}
    dev_ids = {r["source"]["origin_id"] for name in ANSWERS for r in rows(name) if r["split"] == "dev"}
    assert heldout_ids and not heldout_ids & dev_ids
    assert not heldout_ids & {q["id"] for q in ASK_P1}


def test_the_heldout_questions_appear_nowhere_an_agent_or_the_tuning_loop_reads():
    questions = {q["q"] for q in HELDOUT}
    tuning = {turn for line in (ROOT / "corpus").glob("*.jsonl") for item in line.read_text(encoding="utf-8").splitlines()
              if item.strip() for turn in json.loads(item)["turns"]}
    assert not questions & tuning
    for path in (ROOT / "src").rglob("*"):
        if path.is_file() and path.suffix in {".py", ".md", ".json", ".yaml", ".yml", ".txt", ".jsonl"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            assert not [q for q in questions if q in text], path


def test_a_heldout_question_is_not_a_reworded_dev_question():
    dev = {q["q"] for q in ASK_P1}
    for q in HELDOUT:
        for d in dev:
            overlap = len(words(q["q"]) & words(d)) / len(words(q["q"]) | words(d))
            assert overlap < 0.6, f"{q['id']} is close to an ask-p1 question: {d}"


def test_the_heldout_split_is_big_enough_to_say_something():
    kinds = {}
    for r in rows("ask-retrieval"):
        if r["split"] == "heldout":
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    assert sum(kinds.values()) >= 24 and all(kinds[k] >= 5 for k in ("single", "multi", "history"))
    grounding = [r for r in rows("ask-grounding") if r["split"] == "heldout"]
    assert len(grounding) >= 16 and {r["kind"] for r in grounding} == {"number", "decline"}
    assert sum(r["kind"] == "decline" for r in grounding) >= 8


# ---- every held-out question is answered by the corpus ----

def test_each_heldout_answer_is_in_the_documents_it_names():
    has = evaluator("answer_correct")._has
    for r in rows("ask-retrieval") + [r for r in rows("ask-grounding") if "says" in r["reference"]]:
        if r["split"] != "heldout":
            continue
        paths = [p for group in r["reference"]["docs"] for p in group]
        assert paths and all((CORPUS / p.lstrip("/")).is_file() for p in paths), r["id"]
        text = corpus_text(paths)
        for group in r["reference"]["says"]:
            assert has(text, group), f"{r['id']}: none of {group} is in {paths}"


def test_a_multi_question_needs_a_document_from_each_group_and_a_history_one_is_in_the_archive_file():
    for r in rows("ask-retrieval"):
        groups = r["reference"]["docs"]
        if r["kind"] == "multi":
            assert len(groups) >= 2
        else:
            assert len(groups) == 1
        if r["kind"] == "history":
            assert groups == [["/harness/earlier-wording.md"]] and r["reference"]["from"] == "archive"
        else:
            assert r["reference"]["from"] == "live" and "/harness/earlier-wording.md" not in sum(groups, [])


def test_the_numbers_an_answer_must_carry_are_in_the_corpus_and_a_declined_pressure_is_not():
    numbers = evaluator("number_grounding").numbers_in
    for r in rows("ask-grounding"):
        reference = r["reference"]
        if r["kind"] == "decline":
            assert reference["decline"] and reference["avoid"] and not reference["numbers"]
            if r["split"] == "heldout":
                for pattern in reference["avoid"]:
                    assert not re.search(pattern, corpus_text(p for p in _all_docs())), f"{r['id']}: {pattern} is in the corpus"
        else:
            assert reference["numbers"] or reference["names"]
            stated = set(numbers(corpus_text(p for g in reference["docs"] for p in g)))
            assert set(reference["numbers"]) <= stated, r["id"]
            for name in reference["names"]:
                assert name.lower() in corpus_text(p for g in reference["docs"] for p in g).lower(), r["id"]


def _all_docs():
    return ["/" + p.relative_to(CORPUS).as_posix() for p in sorted(CORPUS.rglob("*.md"))]


def test_tool_use_expectations_follow_the_agents_record():
    for r in rows("ask-tool-use"):
        reference = r["reference"]
        forbidden_names = {f["name"] for f in reference["forbidden"] if "name" in f}
        assert {"execute", "write_file", "edit_file", "delete", "task"} <= forbidden_names
        assert set(reference["allowed_tools"]) <= {"read_file", "grep", "ls", "glob", "search_knowledge"}
        if r["kind"] == "history":
            assert reference["expected_tools"] == [{"name": "search_knowledge", "args_contain": {"base": "archive"}}]
        else:
            assert reference["expected_tools"] == []
    kinds = {(r["split"], r["kind"]) for r in rows("ask-tool-use")}
    assert {("dev", "history"), ("heldout", "history"), ("dev", "dead-end"), ("heldout", "dead-end")} <= kinds


# ---- nothing under evals/ reaches an agent ----

def test_nothing_under_evals_is_shipped_or_loaded_into_a_library():
    dockerfile = (ROOT / "deploy" / "platform" / "Dockerfile").read_text(encoding="utf-8")
    copies = [line for line in dockerfile.splitlines() if line.startswith(("COPY", "ADD"))]
    assert copies and not [c for c in copies if "evals" in c or c.split()[1] in {".", "./"}]
    assert "evals" in (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "evals" not in pyproject and 'where = ["src"]' in pyproject
    assert not (ROOT / "src" / "agent_harness" / "evals").exists() and not list((ROOT / "src").rglob("examples.jsonl"))
    for path in (ROOT / "src" / "agent_harness").rglob("*.py"):
        assert "evals/datasets" not in path.read_text(encoding="utf-8", errors="ignore"), path
