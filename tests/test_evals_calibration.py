"""scripts/calibrate_judge.py: the labeling sample, the judge's agreement with a person's labels (Cohen's kappa against a known
example), and the disagreements that become the judge's few-shot examples."""

import json

import pytest

from evals_support import EVALS, load, rows

calibrate = load("scripts/calibrate_judge.py", "calibrate_judge")
kit = load("scripts/evalkit.py", "evalkit_under_test")
GROUNDING = [r for r in rows("ask-grounding") if r["split"] == "dev"]


def pairs(**counts):
    """(human, judge) pairs from counts named hp_jp (human pass, judge pass), hp_jf, hf_jp, hf_jf."""
    names = {"hp_jp": ("pass", "pass"), "hp_jf": ("pass", "fail"), "hf_jp": ("fail", "pass"), "hf_jf": ("fail", "fail")}
    return [names[k] for k, n in counts.items() for _ in range(n)]


# ---- Cohen's kappa ----

def test_kappa_of_the_textbook_two_rater_example():
    # 20 both pass, 5 human pass / judge fail, 10 human fail / judge pass, 15 both fail: po 0.70, chance 0.50, kappa 0.40
    both = pairs(hp_jp=20, hp_jf=5, hf_jp=10, hf_jf=15)
    assert calibrate.cohens_kappa(both) == 0.4
    said = calibrate.agreement(both)
    assert said["n"] == 50 and said["accuracy"] == 0.7 and said["kappa"] == 0.4
    assert said["confusion"] == {"pass": {"pass": 20, "fail": 5}, "fail": {"pass": 10, "fail": 15}}
    assert said["human_pass_rate"] == 0.5 and said["judge_pass_rate"] == 0.6


def test_kappa_is_one_for_perfect_agreement_below_zero_for_worse_than_luck_and_none_when_there_is_nothing_to_measure():
    assert calibrate.cohens_kappa(pairs(hp_jp=10, hf_jf=10)) == 1.0
    assert calibrate.cohens_kappa(pairs(hp_jf=10, hf_jp=10)) == -1.0
    assert calibrate.cohens_kappa(pairs(hp_jp=7, hp_jf=1, hf_jp=1, hf_jf=1)) == 0.375       # 0.80 observed, 0.68 by chance
    assert calibrate.cohens_kappa(pairs(hp_jp=10)) is None                        # always the same label on both sides
    assert calibrate.cohens_kappa([]) is None and calibrate.agreement([])["accuracy"] is None


def test_a_judge_that_always_passes_agrees_often_and_has_kappa_zero():
    always = pairs(hp_jp=9, hf_jp=1)                                              # 90% accuracy by saying pass to everything
    said = calibrate.agreement(always)
    assert said["accuracy"] == 0.9 and said["kappa"] == 0.0


# ---- sampling ----

def result_file(tmp_path, name="20261130T100000Z-abc", split="dev", count=12, judge="groundedness", unjudged=()):
    examples = []
    for i, row in enumerate(GROUNDING[:count]):
        scores = {} if i in unjudged else {judge: {"score": 1.0 if i % 3 else 0.0, "comment": f"the judge's reason {i}"}}
        examples.append({"id": row["id"], "kind": row["kind"], "split": split, "question": row["inputs"]["question"],
                         "answer": f"answer {i}", "passages": [f"passage {i}"], "tool_calls": [], "status": "success",
                         "scores": scores})
    path = tmp_path / "ask-grounding@1" / split / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"dataset": "ask-grounding", "dataset_version": "1", "split": split, "examples": examples,
                                "context": {"notes": "the agent's notes"}}))
    return path


def sampled(tmp_path, results, *extra):
    out = tmp_path / "labels.jsonl"
    args = calibrate.parser().parse_args(["sample", "--judge", "groundedness", "--results", *map(str, results), "--out", str(out), *extra])
    return calibrate.sample(args), out


def test_the_sample_is_seeded_covers_every_kind_alternates_folds_and_hides_the_judges_verdict(tmp_path):
    path = result_file(tmp_path, count=12)
    made, out = sampled(tmp_path, [path], "-n", "8", "--seed", "3")
    text = out.read_text()
    again, _ = sampled(tmp_path, [path], "-n", "8", "--seed", "3")
    other, _ = sampled(tmp_path, [path], "-n", "8", "--seed", "4")
    assert [r["id"] for r in made] == [r["id"] for r in again] and [r["id"] for r in made] != [r["id"] for r in other]
    assert len(made) == 8 and len({r["id"] for r in made}) == 8
    assert {r["kind"] for r in made} == {r["kind"] for r in GROUNDING[:12]}              # every kind in it
    assert [r["fold"] for r in made] == list("abababab")
    first = made[0]
    assert first["label"] is None and first["note"] == "" and first["judge"] == "groundedness"
    assert first["id"] == f"20261130T100000Z-abc:{first['example_id']}" and first["split"] == "dev"
    assert "[passage 0]" in first["evidence"] or "passage" in first["evidence"]
    assert "the agent's notes" in first["evidence"]
    assert "the judge's reason" not in text and "verdict" not in text and "score" not in text   # nothing of the judge's
    assert [json.loads(line)["id"] for line in text.splitlines()] == [r["id"] for r in made]


def test_only_examples_the_judge_scored_are_sampled_and_a_held_out_run_is_refused(tmp_path):
    path = result_file(tmp_path, count=6, unjudged={0, 1, 2})
    made, _ = sampled(tmp_path, [path], "-n", "60")
    assert len(made) == 3
    with pytest.raises(SystemExit, match="held-out run"):
        sampled(tmp_path, [result_file(tmp_path, "20261201T100000Z-abc", split="heldout")])
    with pytest.raises(SystemExit, match="run scripts/run_evals.py"):
        sampled(tmp_path, [result_file(tmp_path, "20261202T100000Z-abc", judge="answer_quality")])


def test_answer_quality_rows_carry_what_a_right_answer_states(tmp_path):
    path = result_file(tmp_path, judge="answer_quality", count=4)
    out = tmp_path / "quality.jsonl"
    args = calibrate.parser().parse_args(["sample", "--judge", "answer_quality", "--results", str(path), "--out", str(out)])
    made = calibrate.sample(args)
    assert all(r["reference"] for r in made) and any("right answer" in r["reference"] or "must not" in r["reference"] for r in made)


# ---- the report ----

def labelled(tmp_path, human):
    """Sample every run and label them as `human` says (a list of pass, fail or None, in order)."""
    path = result_file(tmp_path, count=len(human))
    made, out = sampled(tmp_path, [path], "-n", str(len(human)))
    for row, label in zip(made, human, strict=True):
        row["label"], row["note"] = label, f"why {row['example_id']}" if label else ""
    out.write_text("".join(json.dumps(r) + "\n" for r in made))
    return made, out


def test_the_report_gives_accuracy_kappa_confusion_and_the_disagreements(tmp_path):
    made, labels = labelled(tmp_path, ["pass", "fail", "pass", "pass", "fail", None, "maybe", "pass", "pass", "fail", "pass", "fail"])
    examples = json.loads(open(made[0]["source_file"]).read())["examples"]
    verdicts = {e["id"]: "pass" if e["scores"]["groundedness"]["score"] == 1.0 else "fail" for e in examples}     # the judge's
    args = calibrate.parser().parse_args(["report", "--labels", str(labels), "--disagreements", str(tmp_path / "dis.jsonl"),
                                          "--out", str(tmp_path / "report.json")])
    said = calibrate.report(args)
    assert said["skipped"] == {"unlabelled": 1, "bad_label": 1, "no_judge_score": 0}
    expected = [(row["label"], verdicts[row["example_id"]]) for row in made if row["label"] in ("pass", "fail")]
    assert said["n"] == len(expected) == 10
    assert said["accuracy"] == pytest.approx(sum(a == b for a, b in expected) / 10, abs=1e-4)
    assert said["kappa"] == calibrate.cohens_kappa(expected)
    assert said["disagreements"] == sum(a != b for a, b in expected)
    written = [json.loads(line) for line in (tmp_path / "dis.jsonl").read_text().splitlines()]
    assert len(written) == said["disagreements"] and all(d["human"] != d["judge_verdict"] for d in written)
    assert all(d["judge_reason"].startswith("the judge's reason") and d["note"].startswith("why") for d in written)
    assert json.loads((tmp_path / "report.json").read_text())["n"] == 10 and set(said["by_kind"]) <= {"number", "name", "decline"}


def test_the_report_can_be_taken_on_one_fold(tmp_path):
    made, labels = labelled(tmp_path, ["pass", "fail"] * 6)
    both = calibrate.report(calibrate.parser().parse_args(["report", "--labels", str(labels)]))
    fold_b = calibrate.report(calibrate.parser().parse_args(["report", "--labels", str(labels), "--fold", "b"]))
    fold_a = calibrate.report(calibrate.parser().parse_args(["report", "--labels", str(labels), "--fold", "a"]))
    assert both["n"] == 12 and fold_a["n"] == fold_b["n"] == 6


# ---- few-shot ----

def test_the_disagreements_of_fold_a_become_few_shot_examples_the_judge_reads(tmp_path):
    made, labels = labelled(tmp_path, ["fail"] * 12)                              # the person fails every one; the judge passes 2 in 3
    target = tmp_path / "fewshot.jsonl"
    args = calibrate.parser().parse_args(["fewshot", "--labels", str(labels), "--judge", "groundedness", "--file", str(target)])
    added = calibrate.fewshot(args)
    rows_a = [r for r in made if r["fold"] == "a"]
    verdict = {e["id"]: e for e in json.loads(open(rows_a[0]["source_file"]).read())["examples"]}
    wrong = [r for r in rows_a if verdict[r["example_id"]]["scores"]["groundedness"]["score"] == 1.0]
    assert wrong and len(added) == len(wrong)                                      # fold a's disagreements only
    kept = [json.loads(line) for line in target.read_text().splitlines()]
    assert {k["verdict"] for k in kept} == {"fail"} and all(k["reason"].startswith("why ") for k in kept)
    assert {k["source"] for k in kept} == {r["id"] for r in wrong}
    assert calibrate.fewshot(args) == []                                           # again: nothing new
    assert len(target.read_text().splitlines()) == len(wrong)
    judge = load("evals/judges/groundedness.py", "judge_under_test")
    (tmp_path / "judge" / "fewshot").mkdir(parents=True)
    (tmp_path / "judge" / "fewshot" / "groundedness.jsonl").write_text(target.read_text())
    judge.HERE = str(tmp_path / "judge")
    assert [s["question"] for s in judge.fewshot("groundedness", 6)] == [k["question"] for k in kept][:6]


def test_few_shot_never_comes_from_a_held_out_run_and_a_default_target_is_the_judges_file(tmp_path):
    made, labels = labelled(tmp_path, ["fail"] * 4)
    rows_in = [json.loads(line) for line in labels.read_text().splitlines()]
    rows_in[0]["split"] = "heldout"
    labels.write_text("".join(json.dumps(r) + "\n" for r in rows_in))
    args = calibrate.parser().parse_args(["fewshot", "--labels", str(labels), "--judge", "groundedness", "--file", str(tmp_path / "x.jsonl")])
    with pytest.raises(SystemExit, match="held-out run"):
        calibrate.fewshot(args)
    assert not (tmp_path / "x.jsonl").exists()
    assert (EVALS / "judges" / "fewshot" / "groundedness.jsonl").read_text() == ""          # the shipped file is untouched


def test_a_missing_labels_file_is_said_plainly():
    with pytest.raises(SystemExit, match="no labels file"):
        calibrate.report(calibrate.parser().parse_args(["report", "--labels", "/nonexistent/labels.jsonl"]))
