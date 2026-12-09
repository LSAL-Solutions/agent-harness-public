"""scripts/langfuse_queue.py against a fake Langfuse (httpx.MockTransport): the score configs and queues it sets up, the signals that make
an answer unsure, the order and the cap of the exception queue, the seeded stratified audit, that an answer is never queued twice, the
held-out refusal, the dry run and the ledger. No network and no Langfuse."""

import json
from collections import Counter

import pytest

from evals_support import load
from langfuse_fake import ENV, FakeLangfuse

queue = load("scripts/langfuse_queue.py", "langfuse_queue")
REVIEW = queue.load_review()
AUDITS = {r: f"Leo: audit: {r}" for r in ("answer_correctness", "groundedness", "answer_quality")}


def entry(score, extra=None):
    return {"score": score, "comment": "c", **({"extra": extra} if extra else {})}


def example(i, *, ac=1.0, g=1.0, q=1.0, declined=None, retr=None, served=None, run=True, kind="number", judges=True):
    scores = {"answer_correct": entry(ac), "declined": entry(declined)}
    if judges:
        scores |= {"groundedness": entry(g), "answer_quality": entry(q)}
    if retr is not None:
        scores |= {"retrieval": entry(retr, {"hit_at_k": retr, "k": 5}), "served_retrieval": entry(served, {"hit_at_k": served, "k": 5})}
    return {"id": f"ask-grounding.q{i}", "kind": kind, "run_id": f"run-{i}" if run else None, "scores": scores}


def result(examples, *, arm="haiku", dataset="ask-grounding", split="dev", date="2026-12-08T16:00:00Z", ranker=None):
    out = {"dataset": dataset, "dataset_version": "1", "split": split, "date": date, "arm": arm, "revision": "abc", "examples": examples}
    return out | ({"ranker": ranker} if ranker else {})


def write(tmp_path, name, found):
    path = tmp_path / name
    path.write_text(json.dumps(found))
    return path


def tid(i):
    return queue.lfp.trace_id_of(f"run-{i}")


def ready(**kwargs):
    """A fake Langfuse with both queues set up, and a client on it."""
    fake = FakeLangfuse(**kwargs)
    lf = queue.lfp.Langfuse("http://lf.test", "pk-test", "sk-test", fake.client())
    ids, _ = queue.sync_configs(lf, REVIEW["score_configs"], lambda s: None)
    queue.sync_queues(lf, REVIEW["queues"], ids, lambda s: None)
    fake.writes.clear()
    return fake, lf


def queues_of(fake):
    by_name = {q["name"]: q["id"] for q in fake.queues.values()}
    return {n: [i["objectId"] for i in fake.items[by_name[n]]] for n in (queue.EXCEPTION, *AUDITS.values())}


def audited(fake):
    """Every trace in the three audit queues, in queue order."""
    placed = queues_of(fake)
    return [t for name in AUDITS.values() for t in placed[name]]


# ---- the definitions ----

def test_the_five_rubrics_are_score_configs_with_the_owners_types_and_a_rubric_text_each():
    configs = {c["name"]: c for c in REVIEW["score_configs"]}
    assert {n: c["dataType"] for n, c in configs.items()} == {"answer_correctness": "CATEGORICAL", "groundedness": "BOOLEAN", "answer_quality": "BOOLEAN",
                                                              "turnover": "BOOLEAN", "evidence_complete": "BOOLEAN"}
    assert [c["label"] for c in configs["answer_correctness"]["categories"]] == ["right", "partly right", "wrong"]
    assert all(len(c["description"]) > 40 for c in configs.values()) and "categories" not in configs["groundedness"]
    assert "stated in the evidence" in configs["groundedness"]["description"] and "contradicts" in configs["turnover"]["description"]
    assert [q["name"] for q in REVIEW["queues"]] == [queue.EXCEPTION, *AUDITS.values()]
    assert set(REVIEW["queues"][0]["score_configs"]) == set(configs)
    assert {q["audit"]: q["score_configs"] for q in REVIEW["queues"][1:]} == {r: [r] for r in AUDITS}      # an audit queue, one rubric, one config
    assert queue.audit_queues(REVIEW) == AUDITS and REVIEW["limits"]["audit_rubrics"] == list(AUDITS)
    assert REVIEW["limits"]["exception_cap"] == 40 and REVIEW["limits"]["audit_per_rubric"] == 10 and REVIEW["retired_queues"] == ["Leo: random audit"]


def test_setup_creates_the_configs_then_the_queues_tied_to_them_and_a_second_setup_changes_nothing():
    fake = FakeLangfuse()
    lines = []
    assert queue.main(["setup"], env=ENV, client=fake.client(), say=lines.append) == 0
    assert [w[1] for w in fake.writes] == ["/api/public/score-configs"] * 5 + ["/api/public/annotation-queues"] * 4
    config_ids = {c["name"]: c["id"] for c in fake.configs.values()}
    config_body = fake.writes[0][2]
    assert config_body["name"] == "answer_correctness" and config_body["dataType"] == "CATEGORICAL" and config_body["description"].endswith(queue.TAG)
    assert config_body["categories"] == [{"label": "right", "value": 1}, {"label": "partly right", "value": 0.5}, {"label": "wrong", "value": 0}]
    exception, *audit = (w[2] for w in fake.writes[5:])
    assert exception["name"] == queue.EXCEPTION and sorted(exception["scoreConfigIds"]) == sorted(config_ids.values())
    assert {a["name"]: a["scoreConfigIds"] for a in audit} == {name: [config_ids[r]] for r, name in AUDITS.items()}
    fake.writes.clear()
    lines.clear()
    assert queue.main(["setup"], env=ENV, client=fake.client(), say=lines.append) == 0
    assert fake.writes == [] and sum("unchanged" in line for line in lines) == 9


def test_a_changed_rubric_text_updates_the_config_in_place_and_a_config_not_ours_is_left():
    fake, lf = ready()
    changed = [dict(c, description="a stricter text") for c in REVIEW["score_configs"][:1]]
    ids, count = queue.sync_configs(lf, changed, lambda s: None)
    assert count["updated"] == 1 and [w[0] for w in fake.writes] == ["PATCH"] and fake.writes[0][2]["description"].startswith("a stricter text")
    assert "dataType" not in fake.writes[0][2] and len(fake.configs) == 5
    fake.configs["theirs"] = {"id": "theirs", "name": "turnover", "dataType": "BOOLEAN", "description": "mine", "isArchived": False}
    del fake.configs[ids["answer_correctness"]]
    fake.configs.pop(next(i for i, c in fake.configs.items() if c["name"] == "turnover" and i != "theirs"))
    fake.writes.clear()
    lines = []
    _, count = queue.sync_configs(lf, REVIEW["score_configs"], lines.append)
    assert count["conflicts"] == 1 and any("CONFLICT" in line and "turnover" in line for line in lines)
    assert fake.configs["theirs"]["description"] == "mine"


def test_a_queue_whose_configs_differ_is_reported_because_the_api_cannot_update_it():
    fake, lf = ready()
    fake.queues[next(iter(fake.queues))]["scoreConfigIds"] = ["other"]
    lines = []
    ids = {c["name"]: c["id"] for c in fake.configs.values()}
    _, count = queue.sync_queues(lf, REVIEW["queues"], ids, lines.append)
    assert count["conflicts"] == 1 and count["unchanged"] == 3 and fake.writes == [] and any("DIFFERS" in line for line in lines)


def test_setup_dry_run_writes_nothing():
    fake = FakeLangfuse()
    lines = []
    assert queue.main(["setup", "--dry-run"], env=ENV, client=fake.client(), say=lines.append) == 0
    assert fake.writes == [] and sum("would be created" in line for line in lines) == 9


def test_the_retired_audit_queue_is_emptied_of_its_pending_items_and_left_otherwise_alone():
    fake, lf = ready()
    old = ld_post(fake, lf, "Leo: random audit", f"old {queue.TAG}")
    fake.items[old] = [{"id": f"i{n}", "queueId": old, "objectId": f"t{n}", "objectType": "TRACE", "status": s}
                       for n, s in enumerate(("PENDING", "PENDING", "COMPLETED"))]
    lines = []
    assert queue.retire_queues(lf, ["Leo: random audit", "Leo: not there"], lines.append, dry_run=True) == 2 and fake.writes == []
    assert queue.retire_queues(lf, ["Leo: random audit", "Leo: not there"], lines.append) == 2
    assert [(m, p.rsplit("/", 1)[0]) for m, p, _ in fake.writes] == [("DELETE", f"/api/public/annotation-queues/{old}/items")] * 2
    assert [i["status"] for i in fake.items[old]] == ["COMPLETED"] and old in fake.queues                  # the label stays; the queue is the UI's to rename
    assert any("rename or remove the queue in the UI" in line for line in lines)
    assert queue.retire_queues(lf, ["Leo: random audit"], lines.append) == 0


def test_a_retired_name_that_is_not_ours_is_left_alone():
    fake, lf = ready()
    theirs = ld_post(fake, lf, "Leo: random audit", "made by hand")
    fake.items[theirs] = [{"id": "i0", "queueId": theirs, "objectId": "t0", "objectType": "TRACE", "status": "PENDING"}]
    lines = []
    assert queue.retire_queues(lf, ["Leo: random audit"], lines.append) == 0 and fake.writes == [] and len(fake.items[theirs]) == 1
    assert any("not ours" in line for line in lines)


def ld_post(fake, lf, name, description):
    """A queue made outside the script, as an id."""
    made = queue.ld.sent(lf, "POST", "/api/public/annotation-queues", {"name": name, "description": description, "scoreConfigIds": []}, name, print)
    fake.writes.clear()
    return made["id"]


def test_setup_retires_the_old_audit_queue_after_making_the_new_ones():
    fake = FakeLangfuse()
    queue.main(["setup"], env=ENV, client=fake.client(), say=lambda s: None)
    old = ld_post(fake, queue.lfp.Langfuse("http://lf.test", "pk-test", "sk-test", fake.client()), "Leo: random audit", f"old {queue.TAG}")
    fake.items[old] = [{"id": "i0", "queueId": old, "objectId": "t0", "objectType": "TRACE", "status": "PENDING"}]
    lines = []
    assert queue.main(["setup"], env=ENV, client=fake.client(), say=lines.append) == 0
    assert fake.items[old] == [] and any("removed 1 pending items" in line for line in lines)


# ---- the rule ----

def test_an_answer_the_judges_and_the_code_agree_on_has_no_signal_and_is_high_confidence():
    for ok in (1.0, 0.0):
        found = queue.signal_rule(example(1, ac=ok, g=ok, q=ok))
        assert found == {"signals": [], "confidence": 1.0} and queue.klass_of(found["signals"]) == "high"


def test_two_judges_that_disagree_are_one_signal_and_each_judge_that_differs_from_the_code_is_another():
    assert queue.signal_rule(example(1, ac=1.0, g=1.0, q=0.0))["signals"] == ["judges_disagree", "judge_vs_code:answer_quality"]
    assert queue.signal_rule(example(1, ac=0.0, g=1.0, q=1.0))["signals"] == ["judge_vs_code:groundedness", "judge_vs_code:answer_quality"]
    one = queue.signal_rule(example(1, ac=0.0, g=0.0, q=1.0))
    assert one["signals"] == ["judges_disagree", "judge_vs_code:answer_quality"] and one["confidence"] == 1 / 3
    assert queue.klass_of(["a"]) == "medium" and queue.klass_of(["a", "b"]) == "low"


def test_a_question_to_decline_is_judged_against_declined_when_there_is_no_answer_correct():
    assert queue.signal_rule(example(1, ac=None, declined=1.0, g=1.0, q=1.0))["signals"] == []
    assert queue.signal_rule(example(1, ac=None, declined=0.0, g=1.0, q=1.0))["signals"] == ["judge_vs_code:groundedness", "judge_vs_code:answer_quality"]
    assert queue.code_verdict({"answer_correct": entry(None), "declined": entry(None)}) is None


def test_a_judge_that_could_not_answer_is_a_signal_of_its_own_and_never_a_pass():
    found = queue.signal_rule(example(1, ac=1.0, g=None, q=1.0))
    assert found["signals"] == ["judge_none:groundedness"]
    assert queue.signal_rule(example(1, ac=1.0, g=None, q=None))["signals"] == ["judge_none:groundedness", "judge_none:answer_quality"]
    assert queue.signal_rule(example(1, ac=1.0, judges=False))["signals"] == []          # judges that did not run say nothing


def test_retrieval_served_differently_from_the_in_process_run_is_a_signal():
    assert queue.signal_rule(example(1, judges=False, retr=1.0, served=0.0))["signals"] == ["retrieval_disagree"]
    assert queue.signal_rule(example(1, judges=False, retr=1.0, served=1.0))["signals"] == []
    assert queue.signal_rule(example(1, judges=False, retr=0.0, served=0.0))["signals"] == []


def test_the_jury_rule_refuses_until_the_jury_exists():
    with pytest.raises(SystemExit, match="WP4"):
        queue.RULES["jury"](example(1))


# ---- choosing ----

def cand(i, signals=(), arm="haiku", rubrics=("answer_correctness", "groundedness", "answer_quality")):
    return {"trace_id": f"t{i:03d}", "example_id": f"e{i}", "kind": "number", "dataset": "d@1", "split": "dev", "arm": arm, "result": "r.json",
            "signals": list(signals), "confidence": 1 / (1 + len(signals)), "klass": queue.klass_of(signals), "rubrics": list(rubrics)}


def test_the_exception_queue_takes_the_lowest_confidence_first_and_counts_what_the_cap_leaves():
    cands = [cand(1), cand(2, ["a"]), cand(3, ["a", "b", "c"]), cand(4, ["a", "b"]), cand(5, ["a"]), cand(6, ["a", "b"])]
    queued, over = queue.pick_exception(cands, "s", 4)
    assert [c["trace_id"] for c in queued[:3]][0] == "t003" and {c["trace_id"] for c in queued[1:3]} == {"t004", "t006"}
    assert [c["klass"] for c in queued] == ["low", "low", "low", "medium"] and len(over) == 1 and over[0]["klass"] == "medium"
    assert all(c["signals"] for c in queued + over)                   # an answer with no signal is never flagged
    again, _ = queue.pick_exception(cands, "s", 4)
    assert [c["trace_id"] for c in again] == [c["trace_id"] for c in queued]
    assert queue.pick_exception(cands, "s", 0)[0] == [] and len(queue.pick_exception(cands, "s", -3)[1]) == 5


def test_the_audit_draws_the_same_answers_for_the_same_seed_and_other_answers_for_another():
    cands = [cand(i, arm=("haiku", "super")[i % 2], signals=["x"] * (i % 3)) for i in range(60)]
    rubrics = REVIEW["limits"]["audit_rubrics"]
    a = queue.pick_audit(cands, "seed-1", 10, rubrics)
    assert [(c["trace_id"], r) for c, r in a] == [(c["trace_id"], r) for c, r in queue.pick_audit(cands, "seed-1", 10, rubrics)]
    assert [c["trace_id"] for c, _ in a] != [c["trace_id"] for c, _ in queue.pick_audit(cands, "seed-2", 10, rubrics)]
    assert len(a) == 30 and len({c["trace_id"] for c, _ in a}) == 30 and Counter(r for _, r in a) == {r: 10 for r in rubrics}


def test_the_audit_is_stratified_by_arm_and_confidence_class_within_each_rubric():
    cands = [cand(i, arm=("haiku", "super")[i % 2], signals=["x"] * (i // 2 % 3)) for i in range(120)]
    drawn = queue.pick_audit(cands, "s", 10, REVIEW["limits"]["audit_rubrics"])
    for rubric in REVIEW["limits"]["audit_rubrics"]:
        cells = Counter((c["arm"], c["klass"]) for c, r in drawn if r == rubric)
        assert len(cells) == 6 and max(cells.values()) - min(cells.values()) <= 1, cells     # 2 arms x 3 classes, round robin


def test_the_audit_never_draws_an_excluded_answer_or_one_a_rubric_cannot_label_and_stops_when_the_pool_is_short():
    cands = [cand(i, rubrics=("answer_correctness",) if i < 5 else ("answer_correctness", "groundedness")) for i in range(12)]
    drawn = queue.pick_audit(cands, "s", 10, REVIEW["limits"]["audit_rubrics"], excluded={"t000", "t011"})
    assert "t000" not in {c["trace_id"] for c, _ in drawn} and "t011" not in {c["trace_id"] for c, _ in drawn}
    assert all("answer_quality" != r for _, r in drawn) and Counter(r for _, r in drawn) == {"groundedness": 5, "answer_correctness": 5}
    assert len({c["trace_id"] for c, _ in drawn}) == len(drawn) == 10
    assert all(r in c["rubrics"] for c, r in drawn)


def test_a_pool_too_short_for_every_queue_is_shared_out_and_a_queue_with_answers_already_wants_fewer():
    cands = [cand(i) for i in range(6)]
    rubrics = REVIEW["limits"]["audit_rubrics"]
    assert Counter(r for _, r in queue.pick_audit(cands, "s", 10, rubrics)) == {r: 2 for r in rubrics}
    rest = Counter(r for _, r in queue.pick_audit([cand(i) for i in range(60)], "s", 10, rubrics, room={"groundedness": 3, "answer_quality": 0}))
    assert rest == {"groundedness": 3, "answer_correctness": 10}


# ---- reading result files ----

def test_only_the_newest_result_of_a_dataset_split_and_arm_is_read_and_held_out_is_skipped(tmp_path):
    old = write(tmp_path, "old.json", result([example(1)], date="2026-12-08T10:00:00Z"))
    new = write(tmp_path, "new.json", result([example(2)], date="2026-12-08T12:00:00Z"))
    other = write(tmp_path, "super.json", result([example(3)], arm="super"))
    held = write(tmp_path, "held.json", result([example(4)], split="heldout"))
    lines = []
    chosen = queue.read_results([old, new, other, held], say=lines.append)
    assert sorted(p.name for p, _ in chosen) == ["new.json", "super.json"]
    assert any("held-out" in line and "held.json" in line for line in lines) and any("newest only" in line for line in lines)
    assert sorted(p.name for p, _ in queue.read_results([old, new], all_runs=True)) == ["new.json", "old.json"]
    assert sorted(p.name for p, _ in queue.read_results([tmp_path], say=lines.append)) == ["new.json", "super.json"]


def test_a_ranker_run_is_its_own_series():
    older = result([example(1)], date="2026-12-08T10:00:00Z")
    newer = result([example(2)], date="2026-12-08T12:00:00Z", ranker="euler_frenet")
    assert queue.evalkit.arm_label(newer) == "haiku+euler_frenet" and queue.evalkit.arm_label(older) == "haiku"


# ---- filling the queues ----

def make_results(tmp_path, n=12, **kw):
    """n answers on the haiku arm: every third one has the judges disagree with the code (a low-confidence answer)."""
    rows = [example(i, ac=1.0, g=0.0 if i % 3 == 0 else 1.0, q=0.0 if i % 3 == 0 else 1.0) for i in range(n)]
    return [write(tmp_path, "haiku.json", result(rows, **kw))]


def fill(lf, paths, **kw):
    lines = []
    ledger = queue.fill(lf, queue.read_results(paths, say=lines.append), REVIEW, say=lines.append, **kw)
    return ledger, lines


def test_flagged_answers_go_to_the_exception_queue_as_traces_and_the_audit_takes_a_sample(tmp_path):
    fake, lf = ready()
    ledger, lines = fill(lf, make_results(tmp_path), per_rubric=2, ledger_dir=tmp_path / "ledger")
    placed = queues_of(fake)
    assert sorted(placed[queue.EXCEPTION]) == sorted(tid(i) for i in range(12) if i % 3 == 0)
    assert all(i["objectType"] == "TRACE" for q in fake.items.values() for i in q)
    assert [len(placed[name]) for name in AUDITS.values()] == [2, 2, 2]                                  # each rubric has a queue of its own
    assert len(set(audited(fake))) == 6 and not set(audited(fake)) & set(placed[queue.EXCEPTION])       # no answer in two queues
    assert [e["trace_id"] for e in ledger["exception"]["queued"]] == placed[queue.EXCEPTION]            # in the order they were added
    assert all(e["why"] and e["class"] in ("low", "medium") for e in ledger["exception"]["queued"])
    assert {r: [e["trace_id"] for e in found["queued"]] for r, found in ledger["audit"].items()} == {r: placed[name] for r, name in AUDITS.items()}
    (written,) = (tmp_path / "ledger").glob("*.json")
    assert json.loads(written.read_text())["exception"]["queued"] == ledger["exception"]["queued"]
    assert any("exception" in line and "queued 4" in line for line in lines)


def test_items_are_added_lowest_confidence_first_so_the_oldest_in_the_queue_is_the_least_sure(tmp_path):
    rows = [example(1, ac=1.0, g=1.0, q=0.0), example(2, ac=0.0, g=1.0, q=1.0), example(3, ac=1.0, g=None, q=1.0)]
    fake, lf = ready()
    fill(lf, [write(tmp_path, "r.json", result(rows))], per_rubric=1)
    placed = queues_of(fake)[queue.EXCEPTION]
    assert set(placed[:2]) == {tid(1), tid(2)} and placed[2] == tid(3)                # two signals each, then one


def test_an_answer_already_queued_is_not_added_again_by_a_second_fill(tmp_path):
    fake, lf = ready()
    paths = make_results(tmp_path)
    fill(lf, paths, per_rubric=2)
    first = queues_of(fake)
    fake.writes.clear()
    ledger, lines = fill(lf, paths, per_rubric=2)
    assert fake.writes_to("/items") == [] and queues_of(fake) == first
    assert ledger["exception"]["queued"] == [] and ledger["exception"]["already"] == 4
    assert [found["already"] for found in ledger["audit"].values()] == [2, 2, 2] and all(found["queued"] == [] for found in ledger["audit"].values())


def test_a_second_fill_with_more_answers_adds_only_the_new_ones(tmp_path):
    fake, lf = ready()
    fill(lf, make_results(tmp_path, 12), per_rubric=1)
    before = queues_of(fake)[queue.EXCEPTION]
    fill(lf, make_results(tmp_path, 24), per_rubric=1)
    after = queues_of(fake)[queue.EXCEPTION]
    assert after[:len(before)] == before and sorted(after) == sorted(tid(i) for i in range(24) if i % 3 == 0) and len(set(after)) == len(after)


def test_the_cap_holds_counts_what_it_leaves_and_counts_what_is_already_in_the_queue(tmp_path):
    fake, lf = ready()
    paths = make_results(tmp_path, 30)                                    # ten flagged
    ledger, _ = fill(lf, paths, cap=4, per_rubric=1)
    assert len(queues_of(fake)[queue.EXCEPTION]) == 4 and len(ledger["exception"]["over_cap"]) == 6
    assert {e["trace_id"] for e in ledger["exception"]["over_cap"]}.isdisjoint(queues_of(fake)[queue.EXCEPTION])
    ledger, _ = fill(lf, paths, cap=6, per_rubric=1)
    assert len(queues_of(fake)[queue.EXCEPTION]) == 6 and len(ledger["exception"]["over_cap"]) == 4
    ledger, _ = fill(lf, paths, cap=6, per_rubric=1)
    assert len(queues_of(fake)[queue.EXCEPTION]) == 6 and len(ledger["exception"]["over_cap"]) == 4


def test_a_dry_run_says_what_it_would_queue_and_adds_nothing(tmp_path):
    fake, lf = ready()
    ledger, lines = fill(lf, make_results(tmp_path), dry_run=True, ledger_dir=tmp_path / "ledger")
    assert fake.writes == [] and not (tmp_path / "ledger").exists()
    assert len(ledger["exception"]["queued"]) == 4 and any("would queue 4" in line for line in lines)


def test_the_command_fills_from_result_files_and_a_dry_run_command_writes_no_ledger(tmp_path):
    fake, lf = ready()
    paths = make_results(tmp_path)
    lines = []
    code = queue.main(["fill", str(paths[0]), "--dry-run", "--ledger", str(tmp_path / "led")], env=ENV, client=fake.client(), say=lines.append)
    assert code == 0 and fake.writes == [] and any("would queue" in line for line in lines)
    code = queue.main(["fill", str(paths[0]), "--ledger", str(tmp_path / "led"), "--per-rubric", "1", "--cap", "2"],
                      env=ENV, client=fake.client(), say=lines.append)
    assert code == 0 and len(queues_of(fake)[queue.EXCEPTION]) == 2 and len(list((tmp_path / "led").glob("*.json"))) == 1


def test_held_out_results_are_never_queued(tmp_path, capsys):
    fake, lf = ready()
    held = write(tmp_path, "held.json", result([example(1, g=0.0)], split="heldout"))
    assert queue.main(["fill", str(held)], env=ENV, client=fake.client(), say=lambda s: None) == 2
    assert "no dev result" in capsys.readouterr().err and fake.writes == [] and queue.read_results([held], say=lambda s: None) == []


def test_the_fill_stops_with_a_message_when_the_queues_do_not_exist_yet(tmp_path):
    fake = FakeLangfuse()
    lf = queue.lfp.Langfuse("http://lf.test", "pk-test", "sk-test", fake.client())
    with pytest.raises(SystemExit, match="setup"):
        fill(lf, make_results(tmp_path))


def test_an_answer_whose_trace_langfuse_does_not_know_fails_alone_and_the_rest_are_queued(tmp_path):
    fake, lf = ready(known_traces={tid(0), tid(6), tid(9)})
    ledger, lines = fill(lf, make_results(tmp_path), per_rubric=1)
    assert sorted(queues_of(fake)[queue.EXCEPTION]) == sorted([tid(0), tid(6), tid(9)])
    assert ledger["exception"]["failed"] == [tid(3)] and any("failed" in line and tid(3)[:8] in line for line in lines)


def test_answers_with_no_run_have_no_trace_and_are_left_out(tmp_path):
    fake, lf = ready()
    rows = [example(1, g=0.0, q=1.0), example(2, g=0.0, q=1.0, run=False)]
    fill(lf, [write(tmp_path, "r.json", result(rows))], per_rubric=1)
    assert queues_of(fake)[queue.EXCEPTION] == [tid(1)]


def test_an_excluded_example_or_trace_is_never_audited(tmp_path):
    fake, lf = ready()
    rows = [example(i) for i in range(8)]
    paths = [write(tmp_path, "r.json", result(rows))]
    ledger, _ = fill(lf, paths, per_rubric=10, exclude={"ask-grounding.q0", tid(1)})
    found = set(audited(fake))
    assert tid(0) not in found and tid(1) not in found and len(found) == 6 and [len(f["queued"]) for f in ledger["audit"].values()] == [2, 2, 2]


def test_each_dataset_and_arm_of_a_mixed_fill_is_in_the_audit_and_the_signals_are_counted(tmp_path):
    fake, lf = ready()
    haiku = write(tmp_path, "h.json", result([example(i, g=0.0 if i < 4 else 1.0) for i in range(10)]))
    super_ = write(tmp_path, "s.json", result([example(i + 100) for i in range(10)], arm="super"))
    retrieval = write(tmp_path, "r.json", result([example(i + 200, judges=False, retr=1.0, served=0.0) for i in range(10)],
                                                 arm="haiku", dataset="ask-retrieval"))
    ledger, lines = fill(lf, [haiku, super_, retrieval], per_rubric=10)
    arms = {(e["arm"], e["dataset"]) for found in ledger["audit"].values() for e in found["queued"]}
    sizes = [len(f["queued"]) for f in ledger["audit"].values()]
    assert sum(sizes) == 16 and min(sizes) >= 5                       # 6 + 10 answers the judges agreed on, shared out among the three queues
    assert ("super", "ask-grounding@1") in arms and ("haiku", "ask-grounding@1") in arms
    assert any("retrieval_disagree" in line for line in lines) and any("judge_vs_code" in line for line in lines)
