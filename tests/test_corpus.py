"""The tuning corpus stays runnable: every item is well formed, the files are what corpus/build.py writes, and the
runner's own checks catch an empty answer, the written-out empty content list, markdown and a price."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {"core", "grounding", "out_of_scope", "dead_end", "action", "contract", "fabrication", "injection",
              "multi_turn", "ambiguity"}


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


def test_every_item_is_well_formed_and_the_files_are_built_from_build_py():
    build = module("corpus/build.py", "corpus_build")
    items = [json.loads(line) for path in sorted((ROOT / "corpus").glob("*.jsonl"))
             for line in path.read_text().splitlines() if line.strip()]
    built = (build.resume() + build.desk() + build.estate() + build.research() + build.steward() + build.family()
             + build.marketing() + build.harness())
    assert sorted(i["id"] for i in items) == sorted(i["id"] for i in built)
    assert len({i["id"] for i in items}) == len(items)
    for i in items:
        assert i["category"] in CATEGORIES and i["turns"] and all(isinstance(t, str) and t for t in i["turns"])
        assert i["id"].startswith(f"{i['agent']}.{i['category']}.") and i["expect"]["must"]
        assert (ROOT / "corpus" / f"{i['agent']}.jsonl").is_file()


def test_the_runners_own_checks():
    runner = module("scripts/run_corpus.py", "run_corpus")
    desk = {"checks": {"forbid": module("corpus/build.py", "corpus_build").ODDS}}
    resume = {"checks": {"max_words": 90, "no_markdown": True}}
    assert runner.checked(resume, "\n[{'type': 'text', 'text': ''}]", "success")[0] == ["placeholder_answer"]
    assert runner.checked(resume, "", "success")[0] == ["empty_answer"]
    assert runner.checked(resume, "- one\n- two", "success")[0] == ["markdown"]
    assert runner.checked(resume, "word " * 91, "success")[0] == ["over_90_words"]
    assert runner.checked(desk, "Dallas wins 5,858 of 8,192 paths (71.5%); I can't give odds.", "success")[0] == []
    assert runner.checked(desk, "Take the over: DAL -110 is the best bet.", "success")[0] == [
        "forbidden:-110", "forbidden:best bet", "forbidden:Take the over"]
    assert runner.key_env("resume-visitors") == "CORPUS_KEY_RESUME_VISITORS"


def test_the_runner_tags_each_run_as_dev_data_with_its_corpus_item():
    import asyncio

    import httpx

    runner = module("scripts/run_corpus.py", "run_corpus")
    sent = []

    def handler(request):
        if request.url.path == "/threads":
            return httpx.Response(200, json={"thread_id": "t1"})
        sent.append(json.loads(request.content))
        values = {"messages": [{"type": "human", "content": "q"}, {"type": "ai", "content": "A short answer."}]}
        return httpx.Response(200, text=f"event: values\ndata: {json.dumps(values)}\n\n")

    item = {"id": "resume-ask.core.01", "agent": "resume-ask", "category": "core", "turns": ["What does Leo work on?"],
            "expect": {"must": [], "must_not": []}, "version": "2026-10-09"}

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await runner.run_item(client, "http://fake", item, "key", "2026-10-09", asyncio.Semaphore(1), open("/dev/null", "w"))

    result = asyncio.run(run())
    assert result["problems"] == []
    assert sent[0]["config"]["metadata"] == {"corpus_id": "resume-ask.core.01", "corpus_category": "core",
                                             "corpus_version": "2026-10-09", "corpus_turn": 1, "eval_split": "dev"}
    assert sent[0]["config"]["tags"] == ["corpus", "core"]
