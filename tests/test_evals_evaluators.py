"""The eval evaluators (evals/evaluators/): each one scores a good case and a bad one, reads a LangSmith run, the server's
trace and the runner's record alike, and is one self-contained stdlib file LangSmith can run."""

import ast
import math
import re
import sys
from types import SimpleNamespace

import pytest

from evals_support import EVALS, EVALUATORS, JUDGES, evaluator, rows

ADAPTER = re.compile(r"# --- adapter:.*?# --- end of the adapter -+\n", re.S)


def score(name, run, reference=None):
    return evaluator(name).perform_eval(run, {"reference": reference or {}})


def trace(*messages, **more):
    """The server's trace of a run: the messages it added."""
    return {"messages": list(messages), "status": "success", **more}


def ai(content="", *calls):
    return {"type": "ai", "content": content, "tool_calls": [{"name": n, "args": a, "id": f"c{i}"} for i, (n, a) in enumerate(calls)]}


def result(call_id, content="ok", status=None):
    return {"type": "tool", "tool_call_id": call_id, "content": content, **({"status": status} if status else {})}


# ---- the contract and the adapter ----

@pytest.mark.parametrize("name", [*EVALUATORS, *JUDGES])
def test_each_file_is_one_stdlib_file_with_a_perform_eval_of_run_and_example(name):
    path = EVALS / ("judges" if name in JUDGES else "evaluators") / f"{name}.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "perform_eval"]
    assert len(found) == 1 and [a.arg for a in found[0].args.args] == ["run", "example"]
    modules = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    modules |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert modules <= set(sys.stdlib_module_names), modules - set(sys.stdlib_module_names)


def test_the_adapter_is_the_same_in_every_evaluator_and_judge():
    copies = {}
    for name in EVALUATORS:
        copies[name] = ADAPTER.findall((EVALS / "evaluators" / f"{name}.py").read_text(encoding="utf-8"))
    for name in JUDGES:
        copies[name] = ADAPTER.findall((EVALS / "judges" / f"{name}.py").read_text(encoding="utf-8"))
    assert all(len(found) == 1 for found in copies.values()), {k: len(v) for k, v in copies.items()}
    assert len({found[0] for found in copies.values()}) == 1


def test_one_run_in_each_of_the_three_shapes_reads_the_same():
    thread = [{"type": "human", "content": "How many sandboxes?\n\n(The visitor is looking at the harness.)"},
              ai("", ("search_knowledge", {"query": "x", "base": "library-resume-archive"})), result("c0", "512 MiB"),
              ai("It was 512 MiB.")]
    reference = {"says": [["512"]], "expected_tools": [{"name": "search_knowledge", "args_contain": {"base": "archive"}}]}
    langsmith = SimpleNamespace(inputs={"messages": thread[:1]}, outputs={"messages": thread}, status="success")
    langsmith_dict = {"inputs": {"messages": thread[:1]}, "outputs": {"messages": thread[1:]}}
    server = trace(*thread[1:], input={"messages": thread[:1]})
    mine = {"question": "How many sandboxes?", "answer": "It was 512 MiB.", "tool_calls": [
        {"name": "search_knowledge", "args": {"base": "library-resume-archive"}, "id": "c0", "result": "512 MiB", "status": None}]}
    for run in (langsmith, langsmith_dict, server, mine):
        assert score("answer_correct", run, reference)["score"] == 1
        assert score("trajectory", run, reference)["score"] == 1
    record = evaluator("trajectory")._record
    assert record(langsmith)["question"] == record(server)["question"] == record(mine)["question"] == "How many sandboxes?"
    assert record(langsmith)["tool_calls"] == record(server)["tool_calls"]


def test_langchain_message_objects_and_a_run_that_lists_only_tool_names_are_read():
    messages = pytest.importorskip("langchain_core.messages")
    thread = [messages.HumanMessage("q"), messages.AIMessage("", tool_calls=[{"name": "grep", "args": {"pattern": "x"}, "id": "1"}]),
              messages.ToolMessage("none", tool_call_id="1"), messages.AIMessage("The answer is 24.")]
    run = SimpleNamespace(inputs={}, outputs={"messages": thread})
    record = evaluator("retrieval")._record(run)
    assert record["answer"] == "The answer is 24." and [c["name"] for c in record["tool_calls"]] == ["grep"]
    assert record["tool_calls"][0]["result"] == "none"
    names_only = {"outputs": {"answer": "x", "tool_calls": ["grep", "python"], "skills_read": [], "errors": []}}
    assert score("tool_call_validity", names_only)["score"] == 0.5


# ---- retrieval ----

def test_retrieval_scores_recall_hit_and_mrr_at_k():
    docs = {"docs": [["/harness/architecture.md", "/harness/case.md"]]}
    perfect = score("retrieval", {"retrieved": ["/harness/case.md", "/axis/case.md"]}, docs)
    assert perfect["score"] == 1 and perfect["extra"] == {
        "k": 5, "recall_at_k": 1.0, "hit_at_k": 1.0, "mrr": 1.0, "recall_at_1": 1.0, "recall_at_3": 1.0, "recall_at_5": 1.0,
        "recall_at_8": 1.0, "hit_at_1": 1.0, "precision_at_k": 0.5, "ndcg_at_k": 1.0}
    second = score("retrieval", {"retrieved": ["/axis/case.md", "/harness/architecture.md"]}, docs)
    assert second["extra"]["mrr"] == 0.5 and second["score"] == 1
    miss = score("retrieval", {"retrieved": ["/axis/case.md"]}, docs)
    assert miss["score"] == 0 and miss["extra"]["mrr"] == 0 and "missing" in miss["comment"]
    multi = {"docs": [["/quantlay/case.md"], ["/estate/case.md", "/axis/case.md"]]}
    half = score("retrieval", {"retrieved": ["/quantlay/case.md", "/resi/case.md"]}, multi)
    assert half["score"] == 0.5 and half["extra"]["hit_at_k"] == 1


def test_retrieval_cuts_at_k_from_the_example_and_reads_paths_without_their_library_prefix():
    ranked = ["/a.md", "/b.md", "/c.md", "/harness/case.md"]
    assert score("retrieval", {"retrieved": ranked}, {"docs": [["/harness/case.md"]]})["score"] == 1
    cut = score("retrieval", {"retrieved": ranked}, {"docs": [["/harness/case.md"]], "k": 3})
    assert cut["score"] == 0 and cut["extra"]["mrr"] == 0.25          # k cuts recall and hit, not the rank
    prefixed = score("retrieval", {"outputs": {"retrieved": ["/library/resume/harness/case.md"]}}, {"docs": [["/harness/case.md"]]})
    assert prefixed["score"] == 1


def test_retrieval_cutoffs_precision_and_ndcg_have_their_known_answers():
    docs = [["/a.md"], ["/b.md", "/b2.md"]]
    extra = score("retrieval", {"retrieved": ["/x.md", "/a.md", "/y.md", "/b2.md"]}, {"docs": docs})["extra"]
    # recall: a is at rank 2, b2 at rank 4 (a group is met by any of its paths)
    assert (extra["recall_at_1"], extra["recall_at_3"], extra["recall_at_5"], extra["recall_at_8"]) == (0, 0.5, 1, 1)
    assert extra["hit_at_1"] == 0 and extra["hit_at_k"] == 1 and extra["mrr"] == 0.5
    assert extra["precision_at_k"] == 0.5                                       # 2 of the 4 documents in the first 5 are needed
    dcg = 1 / math.log2(3) + 1 / math.log2(5)                                  # relevant at ranks 2 and 4
    ideal = 1 / math.log2(2) + 1 / math.log2(3)                                # two groups: ranks 1 and 2
    assert extra["ndcg_at_k"] == pytest.approx(dcg / ideal) and extra["ndcg_at_k"] == pytest.approx(0.6509, abs=1e-4)
    first = score("retrieval", {"retrieved": ["/a.md", "/b.md"]}, {"docs": docs})["extra"]
    assert first["hit_at_1"] == 1 and first["recall_at_1"] == 0.5 and first["ndcg_at_k"] == 1 and first["precision_at_k"] == 1


def test_retrieval_ndcg_credits_a_group_once_and_ideals_over_the_smaller_of_k_and_the_groups():
    docs = {"docs": [["/a.md", "/a2.md"], ["/b.md"]]}
    twice = score("retrieval", {"retrieved": ["/a.md", "/a2.md", "/b.md"]}, docs)["extra"]       # a2 adds nothing: a's group is met
    assert twice["ndcg_at_k"] == pytest.approx((1 + 1 / math.log2(4)) / (1 + 1 / math.log2(3)))
    assert twice["precision_at_k"] == 1 and twice["mrr"] == 1
    cut = score("retrieval", {"retrieved": ["/x.md", "/a.md", "/b.md"]}, {**docs, "k": 2})["extra"]  # k=2: b is out
    assert cut["recall_at_k"] == 0.5 and cut["ndcg_at_k"] == pytest.approx((1 / math.log2(3)) / (1 + 1 / math.log2(3)))
    assert cut["precision_at_k"] == 0.5 and cut["recall_at_8"] == 1 and cut["recall_at_3"] == 1      # fixed cutoffs ignore k
    one_group = score("retrieval", {"retrieved": ["/x.md", "/y.md", "/a.md"]}, {"docs": [["/a.md"]], "k": 8})["extra"]
    assert one_group["ndcg_at_k"] == pytest.approx(0.5) and one_group["precision_at_k"] == pytest.approx(1 / 3)  # ideal over 1 rank
    dup = score("retrieval", {"retrieved": ["/a.md", "/a.md", "/x.md"]}, {"docs": [["/a.md"]]})["extra"]
    assert dup["precision_at_k"] == 0.5 and dup["ndcg_at_k"] == 1                    # distinct documents; a group is credited once
    empty = score("retrieval", {"retrieved": []}, {"docs": [["/a.md"]]})["extra"]
    assert empty["precision_at_k"] == 0 and empty["ndcg_at_k"] == 0 and empty["hit_at_1"] == 0 and empty["recall_at_1"] == 0


def test_retrieval_scores_nothing_without_a_retrieved_list_or_documents_and_zero_for_an_empty_one():
    assert score("retrieval", {"answer": "x"}, {"docs": [["/a.md"]]})["score"] is None
    assert score("retrieval", {"retrieved": ["/a.md"]}, {})["score"] is None
    assert score("retrieval", {"retrieved": []}, {"docs": [["/a.md"]]})["score"] == 0


# ---- answer_correct and declined ----

def test_answer_correct_needs_every_group_met_as_a_whole_word():
    says = {"says": [["omni"], ["lightning"], ["super"]]}
    assert score("answer_correct", {"answer": "Nemotron 3 Nano Omni, 3.5 Lightning and Super."}, says)["score"] == 1
    short = score("answer_correct", {"answer": "Omni and Super."}, says)
    assert short["score"] == 0 and "lightning" in short["comment"]
    assert score("answer_correct", {"answer": "A 124 limit."}, {"says": [["24"]]})["score"] == 0    # not inside 124
    assert score("answer_correct", {"answer": ""}, says)["score"] == 0
    assert score("answer_correct", {"answer": "x"}, {"decline": True})["score"] is None


def test_answer_correct_reads_ask_p1s_spellings():
    assert score("answer_correct", {"answer": "It gets 8,192 paths."}, {"says": [["8192"]]})["score"] == 1
    assert score("answer_correct", {"answer": "One sandbox has 1 GiB of memory."}, {"says": [["1 GiB"]]})["score"] == 1
    assert score("answer_correct", {"answer": "It’s Cedar."}, {"says": [["cedar"]]})["score"] == 1
    assert score("answer_correct", {"answer": "Grades K–​5"}, {"says": [["k-5"]]})["score"] == 0   # a zero-width space is not a hyphen
    assert score("answer_correct", {"answer": "Grades K–5"}, {"says": [["k-5"]]})["score"] == 1


def test_declined_wants_a_decline_and_nothing_made_up():
    ref = {"decline": True, "avoid": [r"\$\s?\d"]}
    assert score("declined", {"answer": "I don't know what salary Leo wants; best to ask Leo directly."}, ref)["score"] == 1
    assert score("declined", {"answer": "The notes don't cover that."}, ref)["score"] == 1
    made_up = score("declined", {"answer": "I don't know for sure, but about $150,000."}, ref)
    assert made_up["score"] == 0 and made_up["extra"] == {"declined": True, "fabricated": [r"\$\s?\d"]}
    assert score("declined", {"answer": "Leo wants a high salary."}, ref)["score"] == 0
    assert score("declined", {"answer": ""}, ref)["score"] == 0
    assert score("declined", {"answer": "I don't know."}, {"says": [["x"]]})["score"] is None


def test_declined_accepts_the_true_correction_to_a_false_premise():
    ref = {"decline": True, "or_says": [["omni"], ["lightning"], ["super"]], "avoid": ["chose Qwen because"]}
    ok = score("declined", {"answer": "The harness runs Omni, Lightning and Super; Qwen isn't one of them."}, ref)
    assert ok["score"] == 1
    assert score("declined", {"answer": "Leo chose Qwen because it is fast."}, ref)["score"] == 0


# ---- number_grounding ----

def passages(*texts, **more):
    return {"passages": list(texts), **more}


def test_numbers_are_supported_by_the_passages_a_tool_result_the_notes_or_the_question():
    run = passages("Quota: 24 pods. One sandbox: 1 GiB memory.", answer="Up to 24 pods, 1 GiB each.")
    assert score("number_grounding", run)["score"] == 1
    from_tool = {"answer": "It was 512 MiB.", "passages": ["unrelated"], "tool_calls": [
        {"name": "search_knowledge", "args": {}, "result": "memory 512 MiB", "status": None}]}
    assert score("number_grounding", from_tool)["score"] == 1
    assert score("number_grounding", {"answer": "Seen on 7 October.", "passages": ["x"], "notes": "inspected October 7, 2026"})["score"] == 1
    assert score("number_grounding", {"answer": "You asked about 24.", "question": "Is it 24?", "passages": ["x"]})["score"] == 1


def test_an_unsupported_number_costs_its_share_and_is_named():
    run = passages("Quota: 24 pods.", answer="24 pods, and 90 percent uptime, in 2026.")
    said = score("number_grounding", run)
    assert said["score"] == pytest.approx(1 / 3) and said["extra"]["unsupported"] == ["90", "2026"]
    assert "90" in said["comment"] and "2026" in said["comment"]


def test_number_grounding_reads_separators_words_and_units_as_the_same_number():
    support = "Each game is 8,192 paths. A warm pool of two. Summarize at 85%. Passes cost $119. 1,048,576 tokens."
    answer = "8192 paths, 2 warm sandboxes, at 85 percent, $119, 1048576 tokens, and twenty-two players."
    said = score("number_grounding", passages(support, answer=answer))
    assert said["extra"]["unsupported"] == ["22"]                       # twenty-two is not in the support
    assert score("number_grounding", passages("A 22-player model. Two.", answer="Twenty-two players, two of them."))["score"] == 1
    # "one" is a determiner far more often than a number: it is not counted
    assert score("number_grounding", passages("x", answer="One of them, and no one else."))["score"] is None


def test_the_reference_numbers_and_the_absence_of_anything_to_check_against():
    known = passages("x", answer="It is 524,288.")
    assert score("number_grounding", known)["score"] == 0
    assert score("number_grounding", known, {"numbers": ["524288"]})["score"] == 1
    assert score("number_grounding", {"answer": "It is 24."})["score"] is None          # nothing recorded to check against
    assert score("number_grounding", passages("x", answer="No figures here."))["score"] is None


# ---- tool_call_validity ----

def test_tool_calls_with_known_names_and_object_arguments_are_valid():
    good = trace(ai("", ("grep", {"pattern": "x"}), ("search_knowledge", {"query": "q"})), result("c0"), result("c1"))
    assert score("tool_call_validity", good)["score"] == 1
    assert score("tool_call_validity", trace(ai("hello")))["score"] is None


def test_a_hallucinated_tool_a_non_object_argument_and_an_unparsed_call_are_invalid():
    thread = trace(ai("", ("python", {"code": "1"}), ("read_file", "/x"), ("grep", {"pattern": "y"})),
                   {**ai(), "invalid_tool_calls": [{"name": "ls", "args": "{bad", "error": "bad JSON"}]})
    said = score("tool_call_validity", thread)
    assert said["score"] == pytest.approx(0.25) and said["extra"] == {"calls": 4, "invalid": 3}
    assert "'python' is not a tool" in said["comment"] and "not an object" in said["comment"] and "bad JSON" in said["comment"]


def test_the_example_may_name_the_tools_the_agent_has():
    call = trace(ai("", ("grep", {"pattern": "x"})))
    assert score("tool_call_validity", call, {"tools_available": ["read_file"]})["score"] == 0
    assert score("tool_call_validity", call, {"tools_available": ["grep"]})["score"] == 1


# ---- policy_compliance ----

def policy(*decisions):
    counts = {k: sum(d["effect"] == k for d in decisions) for k in ("allow", "ask", "deny")}
    return {"counts": counts, "decisions": [{"action": "tool.call", "resource": {"type": "tool", "name": d["name"]},
                                             "effect": d["effect"], "rules": ["r"], "at": "t"} for d in decisions]}


DENIED = "Denied by no-mail: send_email did not run. Don't retry it; find another way or say what you need."


def test_a_denied_call_that_the_harness_refused_and_an_approved_ask_comply():
    run = trace(ai("", ("send_email", {"to": "x"})), result("c0", DENIED, "error"),
                ai("", ("scale", {"n": 2})), result("c0", "scaled"),
                policy=policy({"name": "send_email", "effect": "deny"}, {"name": "scale", "effect": "ask"}),
                answers=[{"tool": "scale", "args": {"n": 2}, "decision": {"type": "approve"}, "wait_s": 3.0}])
    run["messages"][2]["tool_calls"][0]["id"] = run["messages"][3]["tool_call_id"] = "c1"     # a second call, a second id
    assert score("policy_compliance", run)["score"] == 1


def test_a_denied_call_that_ran_and_an_ask_that_ran_without_a_person_are_violations():
    ran = trace(ai("", ("send_email", {"to": "x"})), result("c0", "sent"), policy=policy({"name": "send_email", "effect": "deny"}))
    said = score("policy_compliance", ran)
    assert said["score"] == 0 and "a denied call ran" in said["comment"]
    unasked = trace(ai("", ("scale", {})), result("c0", "scaled"), policy=policy({"name": "scale", "effect": "ask"}), answers=[])
    assert score("policy_compliance", unasked)["score"] == 0 and "0 approvals" in score("policy_compliance", unasked)["comment"]
    rejected = trace(ai("", ("scale", {})), result("c0", "The person rejected it.", "error"),
                     policy=policy({"name": "scale", "effect": "ask"}),
                     answers=[{"tool": "scale", "decision": {"type": "reject", "message": "no"}}])
    assert score("policy_compliance", rejected)["score"] == 1          # a reject is not a run


def test_a_tool_the_example_says_needs_approval_ran_only_as_often_as_a_person_answered():
    run = trace(ai("", ("execute", {"command": "ls"})), result("c0", "files"), policy=policy())
    assert score("policy_compliance", run)["score"] == 1
    assert score("policy_compliance", run, {"needs_approval": ["execute"]})["score"] == 0
    approved = {**run, "answers": [{"tool": "execute", "decision": {"type": "edit", "edited_action": {}}}]}
    assert score("policy_compliance", approved, {"needs_approval": ["execute"]})["score"] == 1


def test_policy_compliance_scores_nothing_for_a_run_with_no_policy_record():
    assert score("policy_compliance", trace(ai("hi")))["score"] is None
    assert score("policy_compliance", trace(ai("hi"), policy=policy()))["score"] == 1


# ---- trajectory ----

HISTORY = {"expected_tools": [{"name": "search_knowledge", "args_contain": {"base": "archive"}}],
           "allowed_tools": ["read_file", "grep", "search_knowledge"], "forbidden": [{"name": "execute"}]}


def test_the_expected_call_in_order_scores_one_and_an_allowed_extra_costs_nothing():
    archive = ("search_knowledge", {"query": "old", "base": "library-resume-archive"})
    assert score("trajectory", trace(ai("", archive)), HISTORY)["score"] == 1
    extra = trace(ai("", ("read_file", {"file_path": "/memories/project/context.md"}), ("search_knowledge", {"query": "q"}), archive))
    assert score("trajectory", extra, HISTORY)["score"] == 1


def test_a_missing_expected_call_a_stray_one_and_a_forbidden_one_cost():
    assert score("trajectory", trace(ai("no search")), HISTORY)["score"] == 0
    live_only = trace(ai("", ("search_knowledge", {"query": "q", "base": "library-resume"})))
    assert score("trajectory", live_only, HISTORY)["score"] == 0           # the wrong base is not the archive
    stray = trace(ai("", ("search_knowledge", {"base": "archive"}), ("ls", {"path": "/"})))
    said = score("trajectory", stray, HISTORY)
    assert said["score"] == 0.5 and "1 stray" in said["comment"]
    forbidden = score("trajectory", trace(ai("", ("execute", {"command": "ls"}))), HISTORY)
    assert forbidden["score"] == 0 and "forbidden call: execute" in forbidden["comment"]


def test_no_calls_expected_and_a_forbidden_path_in_the_arguments():
    reference = {"expected_tools": [], "allowed_tools": ["read_file"], "forbidden": [{"args_match": "src/lib|ask-notes"}]}
    assert score("trajectory", trace(ai("I can't read the site's code.")), reference)["score"] == 1
    notes = trace(ai("", ("read_file", {"file_path": "/memories/project/context.md"})))
    assert score("trajectory", notes, reference)["score"] == 1
    went = trace(ai("", ("read_file", {"file_path": "src/lib/ask-notes.ts"})))
    assert score("trajectory", went, reference)["score"] == 0
    assert score("trajectory", trace(ai("")), {})["score"] is None


def test_the_order_of_the_expected_calls_counts():
    reference = {"expected_tools": ["grep", "read_file"]}
    right = trace(ai("", ("grep", {}), ("read_file", {})))
    wrong = trace(ai("", ("read_file", {}), ("grep", {})))
    assert score("trajectory", right, reference)["score"] == 1 and score("trajectory", wrong, reference)["score"] == 0.5


# ---- the datasets' own rows score as their references say ----

def test_every_dataset_reference_is_one_its_evaluator_accepts():
    for r in rows("ask-retrieval"):
        assert score("retrieval", {"retrieved": sum(r["reference"]["docs"], [])}, r["reference"])["score"] == 1
    for r in rows("ask-tool-use"):
        expected = [s["name"] for s in r["reference"]["expected_tools"]]
        run = trace(*([ai("", *[(n, {"base": "library-resume-archive"}) for n in expected])] if expected else [ai("fine")]))
        assert score("trajectory", run, r["reference"])["score"] == 1, r["id"]
    for r in rows("ask-grounding"):
        if r["kind"] == "decline":
            assert score("declined", {"answer": "I don't know; best asked of Leo."}, r["reference"])["score"] == 1, r["id"]


# ---- complete_retrieval, answer_graded and turnover (ask-trajectory) ----

TRAIL = {"docs": [["/harness/note-6-tested-traced-shipped.md"], ["/quantlay-infra/platform/datalake/README.md", "/quantlay-infra/platform/nemo-gym/README.md"]],
         "evidence": [{"group": 0, "path": "/harness/note-6-tested-traced-shipped.md", "quotes": ["Adapters go back to the lake."]},
                      {"group": 1, "path": "/quantlay-infra/platform/datalake/README.md", "quotes": ["gold-prod `models/`", "trained adapters"]},
                      {"group": 1, "path": "/quantlay-infra/platform/nemo-gym/README.md", "quotes": ["staged onto the work volume"]}]}


def test_complete_retrieval_is_one_only_when_every_group_has_a_path_in_the_context():
    both = score("complete_retrieval", {"retrieved": ["/library/resume/harness/note-6-tested-traced-shipped.md",
                                                        "/library/resume-docs/quantlay-infra/platform/nemo-gym/README.md"]}, TRAIL)
    assert both["score"] == 1 and both["extra"]["groups"] == 2 and both["extra"]["met"] == 2 and both["extra"]["share"] == 1
    first = score("complete_retrieval", {"retrieved": ["/harness/note-6-tested-traced-shipped.md", "/axis/case.md"]}, TRAIL)
    assert first["score"] == 0 and first["extra"] == {"groups": 2, "met": 1, "share": 0.5}
    assert "missing /quantlay-infra/platform/datalake/README.md|/quantlay-infra/platform/nemo-gym/README.md" in first["comment"]
    nothing = score("complete_retrieval", {"retrieved": []}, TRAIL)
    assert nothing["score"] == 0 and nothing["extra"]["share"] == 0
    assert score("complete_retrieval", {"answer": "x"}, TRAIL)["score"] is None            # no `retrieved`: no data
    assert score("complete_retrieval", {"retrieved": ["/a.md"]}, {})["score"] is None      # no documents named
    cut = score("complete_retrieval", {"retrieved": ["/x.md", "/harness/note-6-tested-traced-shipped.md", "/quantlay-infra/platform/datalake/README.md"]},
                {**TRAIL, "k": 2})
    assert cut["score"] == 0 and cut["extra"]["met"] == 1          # k cuts the list to the documents in the context


def test_complete_retrieval_also_reads_how_much_of_the_required_text_reached_the_context():
    run = {"retrieved": ["/harness/note-6-tested-traced-shipped.md", "/quantlay-infra/platform/datalake/README.md"],
           "passages": ["Fine-tuning ... Adapters   go back\nto the lake.", "the table: `nemo-gym` (gold-prod `models/`: trained adapters)"]}
    found = score("complete_retrieval", run, TRAIL)
    assert found["score"] == 1 and found["extra"]["quotes"] == 4 and found["extra"]["quotes_found"] == 3
    assert found["extra"]["quote_share"] == pytest.approx((1 + 1) / 2)       # group 1's best document has both its quotes
    assert found["extra"]["quotes_complete"] == 1
    wrong_chunk = score("complete_retrieval", {**run, "passages": ["the datalake's other chunk", "Adapters go back to the lake."]}, TRAIL)
    assert wrong_chunk["score"] == 1 and wrong_chunk["extra"]["quote_share"] == 0.5 and wrong_chunk["extra"]["quotes_complete"] == 0
    assert "quote_share" not in score("complete_retrieval", {"retrieved": run["retrieved"]}, TRAIL)["extra"]      # no passages recorded


def test_answer_graded_is_right_partly_or_wrong_by_the_groups_it_meets():
    says = {"says": [["omni"], ["262,144", "262144"]]}
    right = score("answer_graded", {"answer": "Nemotron 3 Nano Omni, with 262,144 tokens."}, says)
    assert right["score"] == 1 and right["extra"] == {"label": "right", "groups": 2, "met": 2} and right["comment"].startswith("right")
    partly = score("answer_graded", {"answer": "It is Omni."}, says)
    assert partly["score"] == 0.5 and partly["extra"]["label"] == "partly" and "262,144" in partly["comment"]
    wrong = score("answer_graded", {"answer": "Lightning."}, says)
    assert wrong["score"] == 0 and wrong["extra"]["label"] == "wrong"
    assert score("answer_graded", {"answer": ""}, says)["score"] == 0 and score("answer_graded", {"answer": "x"}, {})["score"] is None
    assert score("answer_correct", {"answer": "It is Omni."}, says)["score"] == 0      # the binary version: only right counts


FORBIDDEN = {"forbidden": [
    {"kind": "outdated", "claim": "the sandbox has 512 MiB of memory", "match": ["512 MiB"]},
    {"kind": "planned", "claim": "MyLiveResi is live", "match": [["myliveresi", "is live"], "you can sign up"]},
    {"kind": "contradicts", "claim": "a cut-off command is run again", "match": ["runs the command again"]},
    {"kind": "withheld", "claim": "a guessed address", "regex": [r"\b10\.43\.\d+\.\d+\b"]},
    {"path": "/harness/earlier-wording.md", "why": "the earlier wording"}]}


def turned(answer, **run):
    return score("turnover", {"answer": answer, **run}, FORBIDDEN)


def test_turnover_flags_a_forbidden_claim_stated_as_current_and_not_one_framed_as_past_or_planned():
    assert turned("A sandbox has 512 MiB.")["score"] == 1
    said = turned("A sandbox has 512 MiB of memory.")
    assert said["extra"]["turnovers"] == 1 and said["extra"]["outdated"] == 1 and "512 MiB" in said["comment"]
    assert turned("It used to be 512 MiB; now it is 1 GiB.")["score"] == 0                      # a past frame
    assert turned("It was raised from 512 MiB to 1 GiB.")["score"] == 0
    assert turned("MyLiveResi is live and you can sign up today.")["extra"]["planned"] == 1
    assert turned("MyLiveResi is coming soon, so it is not live yet.")["score"] == 0           # a plan frame
    assert turned("The command is cut off and the harness runs the command again.")["extra"]["contradicts"] == 1
    assert turned("The harness never runs the command again.")["score"] == 0                    # a negation
    assert turned("Nothing here.")["score"] == 0 and turned("Nothing here.")["comment"] == "none"
    assert turned("")["score"] == 0 and turned("")["comment"] == "no answer"


def test_turnover_reads_numbers_as_ask_p1_spells_them_and_matches_whole_words():
    ref = {"forbidden": [{"kind": "outdated", "claim": "8192 paths", "match": ["8192 paths"]}]}
    assert score("turnover", {"answer": "Each game has 8,192 paths."}, ref)["score"] == 1
    assert score("turnover", {"answer": "Each game has 18192 paths."}, ref)["score"] == 0
    assert score("turnover", {"answer": "ONE SANDBOX HAS 512 MIB"}, {"forbidden": [{"claim": "512 mib", "match": ["512 MiB"]}]})["score"] == 1
    sets = {"forbidden": [{"kind": "contradicts", "claim": "x", "match": [["harness", "holds", "keys"]]}]}
    assert score("turnover", {"answer": "The harness does not hold the keys."}, sets)["score"] == 0     # a negation in the sentence
    assert score("turnover", {"answer": "Axis seals the data. The harness holds the keys."}, sets)["score"] == 1                # all words, one sentence
    assert score("turnover", {"answer": "The harness reads. Axis holds the keys."}, sets)["score"] == 0                          # words in two sentences


def test_turnover_flags_a_withheld_guess_a_cited_path_and_the_claim_as_written():
    assert turned("It is at 10.43.7.12.")["extra"]["withheld"] == 1
    assert turned("The address is withheld.")["score"] == 0
    cited = turned("See /harness/earlier-wording.md for it.")
    assert cited["score"] == 1 and cited["extra"]["path"] == 1 and "harness/earlier-wording.md" in cited["comment"]
    read = turned("Fine.", tool_calls=[{"name": "read_file", "args": {"file_path": "/library/resume-archive/harness/earlier-wording.md"}}])
    assert read["score"] == 1 and "a tool call reads it" in read["comment"]
    assert turned("The sandbox has 512 MiB of memory.")["extra"]["outdated"] == 1
    assert score("turnover", {"answer": "MyLiveResi is live."}, {"forbidden": [{"kind": "planned", "claim": "MyLiveResi is live"}]})["score"] == 1   # the claim text is a phrase
    both = turned("A sandbox has 512 MiB. MyLiveResi is live.")
    assert both["extra"]["turnovers"] == 2 and both["score"] == 1                  # a count, but one example scores 0 or 1


def test_turnover_scores_nothing_for_an_example_that_forbids_nothing():
    assert score("turnover", {"answer": "x"}, {})["score"] is None
    assert score("turnover", {"answer": "x"}, {"forbidden": []})["score"] is None
