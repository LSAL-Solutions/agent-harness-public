"""scripts/run_evals.py's `run()` after it was split into `prepare`, `Prepared.one` and `write_result`: on a fake agent server
and a stubbed retrieval it gives the result files, and prints the lines, the pre-split `run()` gave. The golden file was written
by that `run()`; only the numbers a clock decides (times, latencies) are left out of the comparison. Also `Retrieval.with_ranker`."""

import asyncio
import json
import re
from pathlib import Path

import httpx
import pytest

from evals_support import load
from test_evals_runner import LIVE, Server, sibling

runner = load("scripts/run_evals.py", "run_evals_for_refactor")
GOLDEN = Path(__file__).parent / "golden" / "run_evals_result.json"
SYNTHETIC = {"name": "synth", "version": "3", "evaluators": ["retrieval", "complete_retrieval", "answer_graded", "answer_correct", "turnover"],
             "judges": [], "retrieval": True, "examples_sha256": "ab" * 32, "source": {"corpus": {"commit": "c0ffee"}}}
KINDS = ("single_fact", "what_changed", "multi_step", "turnover_trap")


def row(kind, n, split="dev"):
    docs = [[f"/{kind}/a{n}.md"], [f"/{kind}/b{n}.md"]][:1 if kind == "single_fact" else 2]
    return {"id": f"synth.{kind}-{n}", "split": split, "kind": kind,
            "inputs": {"agent": "resume-ask", "question": f"What about {kind} {n}?", "looking": "the work page"},
            "reference": {"docs": docs, "says": [[f"{kind}-{n} says"]], "evidence": [],
                          "forbidden": [{"kind": "outdated", "claim": f"old {kind} {n}", "match": [f"old {kind} {n}"]}]},
            "source": {"origin": "test"}}


ROWS = [row(kind, n) for n, kind in enumerate(KINDS)] + [row("multi_step", 9, split="heldout")]


class Stub:
    """The in-process retrieval, standing in: it retrieves each question's own documents, bar the second step on one kind."""

    corpus, docs_corpus = "stub", None

    def run(self, question, source="live"):
        kind = re.search(r"about (\w+) ", question).group(1)
        docs = next(r["reference"]["docs"] for r in ROWS if r["inputs"]["question"] == question)
        found = [d[0] for d in docs][:1 if kind == "turnover_trap" else 2]
        return {"retrieved": found, "candidates": [*found, "/other.md"], "passages": [f"passage of {d}" for d in found],
                "retrieval_s": 0.25, "passages_n": len(found), "passages_tokens": 10}


def answer(question):
    return " ".join(f"{k}-{n} says" for n, k in enumerate(KINDS) if f"about {k} {n}" in question) or "I do not know."


@pytest.fixture(autouse=True)
def clocks(monkeypatch):
    monkeypatch.setenv("EVAL_KEY_RESUME_VISITORS", "platform-key")
    monkeypatch.delenv("HARNESS_REVISION", raising=False)
    monkeypatch.setattr(runner.evalkit, "utc", lambda now=None: "20261208T100000Z")
    monkeypatch.setattr(runner.evalkit, "iso", lambda now=None: "2026-12-08T10:00:00Z")
    monkeypatch.setattr(runner.evalkit, "checkout_revision", lambda path=None: "abc123def456")
    monkeypatch.setattr(runner.evalkit, "dataset", lambda name, root=None: (SYNTHETIC, ROWS))


def steady(value):
    """The numbers a clock decides, left out: what is compared is everything else."""
    if isinstance(value, dict):
        return {k: (None if k in {"latency_s", "ttft_s", "model_ttft_s", "model_s", "server_duration_s", "started_at"} and not isinstance(v, dict)
                    else {"n": v.get("n")} if k in {"latency_s", "ttft_s", "model_ttft_s", "model_s", "server_duration_s"}
                    else steady(v)) for k, v in value.items()}
    return [steady(v) for v in value] if isinstance(value, list) else value


def scenario(tmp_path, capsys, *argv, server=None, retrieval=Stub(), retrieval_only=False):
    server = server or Server(answer)
    args = runner.parser().parse_args(["synth", *argv, "--out", str(tmp_path / "evals"), "--server", "http://fake"])
    result, path = asyncio.run(runner.run(args, server.client(), retrieval=retrieval))
    printed = capsys.readouterr().out
    printed = re.sub(r"latency p50 \S+ p95 \S+ p99 \S+", "latency p50 X p95 X p99 X", printed.replace(str(tmp_path), "<tmp>"))
    printed = re.sub(r"(?m)^(latency_s|ttft_s|model_ttft_s|model_s|server_duration_s)( +\d+) .*$", r"\1\2 (timings left out)", printed)
    assert json.loads(path.read_text(encoding="utf-8")) == result            # the file is the result
    lines = printed.splitlines()
    lines = [*sorted(line for line in lines if line.startswith("synth.")), *(line for line in lines if not line.startswith("synth."))]
    # (an example's line is printed when it is scored, and the retrieval runs in threads: the order of those lines is not fixed)
    return {"result": steady(result), "file": str(path.relative_to(tmp_path / "evals")), "printed": lines,
            "requests": [steady(b) for b in server.bodies]}


def scenarios(tmp_path, capsys):
    agents = (LIVE, sibling("euler", retrieve_first_ranker="euler_frenet"))
    out = {"live": scenario(tmp_path, capsys),
           "arm": scenario(tmp_path, capsys, "--arm", "euler", server=Server(answer, agents=agents)),
           "retrieval_only": scenario(tmp_path, capsys, "--retrieval-only", "--ranker", "euler_frenet",
                                      server=Server(answer, status=404)),
           "refused": scenario(tmp_path, capsys, "--limit", "2", server=Server(lambda q: "", status=500)),
           "heldout": scenario(tmp_path, capsys, "--split", "heldout", "--heldout")}
    return out


def test_run_gives_the_result_the_file_and_the_lines_it_gave_before_it_was_split(tmp_path, capsys):
    found = scenarios(tmp_path, capsys)
    if not GOLDEN.exists():                                       # written once, by the pre-split run()
        GOLDEN.write_text(json.dumps(found, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        pytest.fail("the golden file was missing and has been written: run again")
    assert json.loads(json.dumps(found, sort_keys=True)) == json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_a_request_that_raises_ends_run_but_is_an_example_with_no_answer_for_a_tolerant_prepared_run(tmp_path):
    class Dropped(Server):
        def handler(self, request):
            if request.url.path.endswith("/runs/stream"):
                raise httpx.ConnectError("the connection dropped")
            return super().handler(request)

    args = runner.parser().parse_args(["synth", "--out", str(tmp_path / "evals"), "--server", "http://fake"])
    with pytest.raises(httpx.ConnectError):                                       # run(): as it always did
        asyncio.run(runner.run(args, Dropped(answer).client(), retrieval=Stub()))

    async def tolerant():
        prepared = await runner.prepare(args, Dropped(answer).client(), retrieval=Stub(), tolerant=True, say=lambda line: None)
        return await asyncio.gather(*(prepared.one(r) for r in prepared.picked))

    done = asyncio.run(tolerant())
    assert [d["status"] for d in done] == ["error"] * 4 and done[0]["error"] == "ConnectError: the connection dropped"
    assert done[0]["answer"] == "" and done[0]["scores"]["answer_graded"]["score"] == 0.0 and done[0]["retrieved"]
