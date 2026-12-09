"""scripts/evidence.py: the published numbers are regenerated from the latest complete results, each with n, dataset version
and date; a partial run or a changed dataset is left out; a regression is published beside its previous value; and ask-p1's
historical runs come in, read with git, labelled as a dev set seen in tuning."""

import asyncio
import json
import subprocess

import pytest

from evals_support import load, manifest, rows
from test_evals_runner import Server, Stub, right_answer

evidence = load("scripts/evidence.py", "evidence")
kit = load("scripts/evalkit.py", "evalkit_under_test")
runner = load("scripts/run_evals.py", "run_evals")
SHA = manifest("ask-retrieval")["examples_sha256"]
REQUIRED = {"id", "label", "value", "n", "dataset", "dataset_version", "split", "revision", "date", "source"}


def example(kind, retrieval=None, answer=None, extra=None):
    scores = {}
    if retrieval is not None:
        scores["retrieval"] = {"score": retrieval, "extra": extra or {"hit_at_k": 1.0 if retrieval else 0.0, "mrr": retrieval}}
    if answer is not None:
        scores["answer_correct"] = {"score": answer}
    return {"id": f"ask-retrieval.{kind}.{retrieval}.{answer}", "kind": kind, "scores": scores, "latency_s": 2.0}


def write(root, stamp, *, split="dev", revision="aaaaaaaaaaaa", examples=None, partial=False, version="1", sha=SHA, mode="server",
          dataset="ask-retrieval", latency=(2.0, 3.0), arm=None, ranker=None):
    examples = examples if examples is not None else [example("single", 1.0, 1.0), example("single", 1.0, 0.0),
                                                      example("multi", 0.5, 1.0), example("multi", 0.0, 0.0)]
    path = root / f"{dataset}@{version}" / split / f"{stamp}-{revision}{f'-{arm}' if arm else ''}{f'-{ranker}' if ranker else ''}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        **({"arm": arm} if arm else {}), **({"ranker": ranker} if ranker else {}), "dataset": dataset, "dataset_version": version, "dataset_sha256": sha, "split": split, "date": f"2026-12-{stamp[6:8]}T10:00:00Z",
        "revision": revision, "mode": mode, "partial": partial, "examples": examples,
        "summary": {"models": {"agent": "m", "answered": ["m"], "judge": None},
                    "latency_s": {"n": len(examples), "median": latency[0], "p95": latency[1]}}}))
    return path


def by_id(found):
    return {n["id"]: n for n in found}


def test_every_number_carries_its_value_n_dataset_version_split_revision_date_and_source(tmp_path):
    write(tmp_path, "20261201T100000Z", split="heldout")
    found, excluded = evidence.from_results(tmp_path)
    assert excluded == [] and found
    for n in found:
        assert REQUIRED <= set(n) and n["n"] > 0 and n["dataset_version"] == "1" and n["source"].endswith("-aaaaaaaaaaaa.json")
        assert n["split"] == "heldout" and n["seen_in_tuning"] is False and "held-out set, never used in tuning" in n["label"]
        assert n["revision"] == "aaaaaaaaaaaa" and n["date"] == "2026-12-01T10:00:00Z" and "ask-retrieval v1" in n["label"]
    numbers = by_id(found)
    assert numbers["ask-retrieval@1.heldout.retrieval.mean"]["value"] == 0.625 and numbers["ask-retrieval@1.heldout.retrieval.mean"]["n"] == 4
    assert numbers["ask-retrieval@1.heldout.retrieval.pass_rate"]["value"] == 0.5
    assert numbers["ask-retrieval@1.heldout.retrieval.hit_at_k"]["value"] == 0.75
    assert numbers["ask-retrieval@1.heldout.retrieval.mean.multi"]["value"] == 0.25
    assert numbers["ask-retrieval@1.heldout.answer_correct.pass_rate.single"]["n"] == 2
    assert numbers["ask-retrieval@1.heldout.latency.latency_median"]["value"] == 2.0
    assert numbers["ask-retrieval@1.heldout.latency.latency_p95"]["direction"] == "lower"


def test_a_dev_number_is_labelled_as_seen_in_tuning(tmp_path):
    write(tmp_path, "20261201T100000Z", split="dev")
    found, _ = evidence.from_results(tmp_path)
    assert all(n["seen_in_tuning"] is True and "dev set, seen in tuning" in n["label"] for n in found)


def test_only_the_latest_run_of_a_series_is_published_and_a_regression_is_published_with_it(tmp_path):
    older = [example("single", 1.0, 1.0), example("single", 1.0, 1.0)]
    newer = [example("single", 1.0, 1.0), example("single", 0.0, 0.0)]
    write(tmp_path, "20261201T100000Z", examples=older, revision="old", latency=(2.0, 3.0))
    write(tmp_path, "20261202T100000Z", examples=newer, revision="new", latency=(2.5, 4.0))
    write(tmp_path, "20261203T100000Z", examples=older, split="heldout", revision="other-split")
    found, _ = evidence.from_results(tmp_path)
    numbers = by_id(found)
    mean = numbers["ask-retrieval@1.dev.retrieval.mean"]
    assert mean["value"] == 0.5 and mean["revision"] == "new"
    assert mean["previous"] == {"value": 1.0, "n": 2, "revision": "old", "date": "2026-12-01T10:00:00Z",
                                "source": mean["previous"]["source"], "change": -0.5, "regressed": True}
    slower = numbers["ask-retrieval@1.dev.latency.latency_median"]
    assert slower["value"] == 2.5 and slower["previous"]["change"] == 0.5 and slower["previous"]["regressed"] is True   # lower is better
    assert numbers["ask-retrieval@1.heldout.retrieval.mean"]["previous"] is None              # its own series
    improved = evidence.with_previous([{"id": "x", "value": 0.9, "n": 1, "stat": "mean", "revision": "r", "date": "d", "source": "s"}],
                                      [{"id": "x", "value": 0.8, "n": 1, "revision": "q", "date": "c", "source": "t"}])
    assert improved[0]["previous"]["change"] == 0.1 and improved[0]["previous"]["regressed"] is False


def test_a_partial_run_and_a_dataset_that_changed_without_a_new_version_are_left_out_and_said_so(tmp_path):
    whole = write(tmp_path, "20261201T100000Z", revision="whole")
    write(tmp_path, "20261202T100000Z", partial=True, revision="part")
    write(tmp_path, "20261203T100000Z", sha="0" * 64, revision="edited")
    (tmp_path / "ask-retrieval@1" / "dev" / "20261204T100000Z-junk.json").write_text("{not json")
    (tmp_path / "ask-retrieval@1" / "dev" / "20261205T100000Z-odd.json").write_text(json.dumps({"hello": 1}))
    found, excluded = evidence.from_results(tmp_path)
    assert {n["revision"] for n in found} == {"whole"} and found[0]["source"].endswith(whole.name)
    reasons = {e["source"].rsplit("-", 1)[-1]: e["reason"] for e in excluded}
    assert reasons["part.json"].startswith("a partial run") and reasons["edited.json"] == "the dataset changed without a new version"
    assert reasons["junk.json"] == "not JSON" and reasons["odd.json"].startswith("not a result file")


def test_results_of_an_older_dataset_version_are_still_published_under_that_version(tmp_path):
    write(tmp_path, "20261201T100000Z", version="0", sha="whatever")
    found, excluded = evidence.from_results(tmp_path)
    assert found and not excluded and {n["dataset_version"] for n in found} == {"0"} and found[0]["id"].startswith("ask-retrieval@0.")


def test_a_retrieval_only_run_is_its_own_series_and_the_output_is_the_same_every_time(tmp_path):
    write(tmp_path, "20261201T100000Z")
    write(tmp_path, "20261202T100000Z", mode="retrieval-only", examples=[example("single", 1.0)])
    first, _ = evidence.from_results(tmp_path)
    second, _ = evidence.from_results(tmp_path)
    assert first == second
    ids = {n["id"] for n in first}
    assert "ask-retrieval@1.dev.retrieval.mean" in ids and "ask-retrieval@1.dev.retrieval-only.retrieval.mean" in ids
    assert all("no model" in n["method"] for n in first if "retrieval-only" in n["id"])


def test_an_arms_run_is_its_own_series_named_for_the_arm_and_never_the_previous_of_another(tmp_path):
    write(tmp_path, "20261201T100000Z", examples=[example("single", 1.0, 1.0)], arm="super")
    write(tmp_path, "20261202T100000Z", examples=[example("single", 0.0, 0.0)])
    write(tmp_path, "20261203T100000Z", examples=[example("single", 0.5, 0.5)], arm="haiku")
    found, excluded = evidence.from_results(tmp_path)
    numbers = by_id(found)
    assert excluded == []
    assert numbers["ask-retrieval@1.dev.retrieval.mean"]["value"] == 0 and numbers["ask-retrieval@1.dev.retrieval.mean"]["arm"] == "live"
    assert numbers["ask-retrieval@1.dev.arm-super.retrieval.mean"]["value"] == 1.0
    assert numbers["ask-retrieval@1.dev.arm-haiku.retrieval.mean"]["arm"] == "haiku"
    assert "arm haiku" in numbers["ask-retrieval@1.dev.arm-haiku.retrieval.mean"]["label"]
    assert all(n["previous"] is None for n in found)                                           # each arm's first run
    write(tmp_path, "20261204T100000Z", examples=[example("single", 1.0, 1.0)], arm="haiku")
    again = by_id(evidence.from_results(tmp_path)[0])
    assert again["ask-retrieval@1.dev.arm-haiku.retrieval.mean"]["previous"]["value"] == 0.5
    assert again["ask-retrieval@1.dev.retrieval.mean"]["previous"] is None


def test_a_rankers_run_is_its_own_series_and_a_cosine_run_is_the_series_it_always_was(tmp_path):
    write(tmp_path, "20261201T100000Z", examples=[example("single", 1.0, 1.0)], ranker="cosine")          # the default, named
    write(tmp_path, "20261202T100000Z", examples=[example("single", 0.0, 0.0)], ranker="euler_frenet")
    write(tmp_path, "20261203T100000Z", examples=[example("single", 0.5, 0.5)], ranker="rerank", arm="haiku")
    write(tmp_path, "20261204T100000Z", examples=[example("single", 0.25, 0.25)])                          # no ranker field: cosine
    found, excluded = evidence.from_results(tmp_path)
    numbers = by_id(found)
    assert excluded == []
    assert numbers["ask-retrieval@1.dev.retrieval.mean"]["value"] == 0.25 and "ranker" not in numbers["ask-retrieval@1.dev.retrieval.mean"]
    assert numbers["ask-retrieval@1.dev.retrieval.mean"]["previous"]["value"] == 1.0                      # cosine's own previous run
    euler = numbers["ask-retrieval@1.dev.ranker-euler_frenet.retrieval.mean"]
    assert euler["value"] == 0 and euler["ranker"] == "euler_frenet" and euler["previous"] is None and "ranker euler_frenet" in euler["label"]
    both = numbers["ask-retrieval@1.dev.arm-haiku.ranker-rerank.retrieval.mean"]
    assert both["arm"] == "haiku" and both["ranker"] == "rerank" and "arm haiku, ranker rerank" in both["label"]


def test_the_new_retrieval_extras_have_labels(tmp_path):
    extra = {"k": 5, "recall_at_k": 1.0, "hit_at_k": 1.0, "mrr": 1.0, "recall_at_1": 1.0, "precision_at_k": 0.5, "ndcg_at_k": 0.9}
    write(tmp_path, "20261201T100000Z", examples=[example("single", 1.0, extra=extra)])
    labels = {n["stat"]: n["label"] for n in evidence.from_results(tmp_path)[0] if n["evaluator"] == "retrieval"}
    assert "nDCG@5" in labels["ndcg_at_k"] and "precision@5" in labels["precision_at_k"] and "recall@1" in labels["recall_at_1"]


def test_main_writes_evidence_json_without_a_timestamp_of_its_own(tmp_path, capsys):
    write(tmp_path, "20261201T100000Z", split="heldout")
    write(tmp_path, "20261202T100000Z", partial=True)
    assert evidence.main(["--results", str(tmp_path)]) == 0
    out = json.loads((tmp_path / "evidence.json").read_text())
    assert out["as_of"] == "2026-12-01T10:00:00Z" and out["imported_ask_p1"] is False and out["generator"] == "scripts/evidence.py"
    assert [n["id"] for n in out["numbers"]] == sorted(n["id"] for n in out["numbers"])
    assert out["excluded"][0]["reason"].startswith("a partial run")
    assert "held-out" in capsys.readouterr().out
    before = (tmp_path / "evidence.json").read_text()
    evidence.main(["--results", str(tmp_path)])
    assert (tmp_path / "evidence.json").read_text() == before                      # evidence.json is not read back in as a result


# ---- from real runner output ----

def test_numbers_come_from_the_runners_own_files(tmp_path, monkeypatch):
    monkeypatch.setenv("EVAL_KEY_RESUME_VISITORS", "platform-key")
    grounding = {r["inputs"]["question"]: r for r in rows("ask-grounding") if r["split"] == "dev"}
    stub = Stub({q: [p for g in r["reference"].get("docs", []) for p in g] for q, r in grounding.items()})
    results = tmp_path / "results"
    args = runner.parser().parse_args(["ask-grounding", "--out", str(results), "--server", "http://fake"])
    server = Server(lambda q: right_answer(grounding[q]))
    asyncio.run(runner.run(args, server.client(), retrieval=stub))
    found, excluded = evidence.from_results(results)
    numbers = by_id(found)
    assert not excluded
    assert numbers["ask-grounding@1.dev.answer_correct.pass_rate"]["value"] == 1.0
    assert numbers["ask-grounding@1.dev.declined.pass_rate"]["n"] == 11 and numbers["ask-grounding@1.dev.number_grounding.mean"]["value"] == 1.0
    assert all(n["revision"] == "0123456789ab" for n in found)


# ---- ask-p1's historical results, read with git ----

def p1_row(id, kind, **fields):
    return {"id": id, "kind": kind, "q": "?", "answer": "a", **fields}


@pytest.fixture
def live_resume(tmp_path):
    repo = tmp_path / "live_resume"
    folder = repo / "evals" / "ask-p1" / "results"
    folder.mkdir(parents=True)
    final = {"arm": "p1", "retrieval_only": False, "rows": [
        p1_row("a", "single", doc_admitted=True, doc_candidate=True, context_has_answer=True, ok=True),
        p1_row("b", "single", doc_admitted=True, doc_candidate=True, context_has_answer=False, ok=False),
        p1_row("c", "single", doc_admitted=False, doc_candidate=True, context_has_answer=False, ok=False),
        p1_row("d", "single", doc_admitted=True, doc_candidate=True, context_has_answer=True, ok=True),
        p1_row("e", "unanswerable", declined=True, fabricated=[], ok=True), p1_row("f", "unanswerable", declined=True, fabricated=["x"], ok=False),
        p1_row("g", "history", archive_top3=True, ok=False)]}
    (folder / "p1-final-run1.json").write_text(json.dumps(final))
    (folder / "p1-retrieval.json").write_text(json.dumps({**final, "retrieval_only": True}))
    (folder / "notes.md").write_text("not a result")
    for command in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "results"]):
        subprocess.run(["git", "-C", str(repo), *command], check=True, capture_output=True)
    commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    return repo, commit


def test_ask_p1s_runs_come_in_with_their_own_method_and_as_a_dev_set_seen_in_tuning(live_resume):
    repo, commit = live_resume
    found = evidence.import_ask_p1(repo, commit)
    numbers = by_id(found)
    short = commit[:7]
    assert not [n for n in found if "retrieval" in n["source"]]                    # a retrieval-only run has no answers: left out
    admitted = numbers[f"ask-p1@{short}.dev.p1-final-run1.doc_admitted.single"]
    assert (admitted["value"], admitted["n"]) == (0.75, 4)
    assert numbers[f"ask-p1@{short}.dev.p1-final-run1.ok.unanswerable"]["value"] == 0.5
    assert numbers[f"ask-p1@{short}.dev.p1-final-run1.ok.all"]["n"] == 7 and numbers[f"ask-p1@{short}.dev.p1-final-run1.archive_top3.history"]["value"] == 1.0
    assert numbers[f"ask-p1@{short}.dev.p1-final-run1.declined.unanswerable"]["value"] == 1.0
    for n in found:
        assert REQUIRED <= set(n) and n["historical"] is True and n["seen_in_tuning"] is True and n["split"] == "dev"
        assert "dev set, seen in tuning" in n["label"] and "in-process" in n["method"] and "not the agent server" in n["method"]
        assert n["dataset"] == "ask-p1" and n["dataset_version"] == short and n["source"] == f"live-resume@{short}:evals/ask-p1/results/p1-final-run1.json"
        assert n["revision"] is None and n["arm"] == "p1"
    assert len({n["id"] for n in found}) == len(found)


def test_the_import_is_optional_and_an_unreadable_repository_says_so(live_resume, tmp_path):
    write(tmp_path / "results", "20261201T100000Z")
    plain = evidence.build(evidence_args(tmp_path / "results"))
    assert plain["imported_ask_p1"] is False and not [n for n in plain["numbers"] if n["dataset"] == "ask-p1"]
    repo, commit = live_resume
    with_p1 = evidence.build(evidence_args(tmp_path / "results", import_ask_p1=True, live_resume=str(repo), commit=commit))
    assert with_p1["imported_ask_p1"] is True and {n["dataset"] for n in with_p1["numbers"]} == {"ask-retrieval", "ask-p1"}
    assert [n["id"] for n in with_p1["numbers"]] == sorted(n["id"] for n in with_p1["numbers"])
    with pytest.raises(SystemExit, match="git"):
        evidence.import_ask_p1(tmp_path / "nowhere", commit)


def evidence_args(results, **more):
    import argparse
    return argparse.Namespace(**{"results": str(results), "import_ask_p1": False, "live_resume": "", "commit": evidence.ASK_P1_COMMIT, **more})
