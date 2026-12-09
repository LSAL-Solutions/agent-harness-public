"""scripts/langfuse_datasets.py against a fake Langfuse (httpx.MockTransport): the payloads of the imported datasets and the
reference dataset, that a second run writes nothing, that held-out rows never reach an item, the dry run, and that a dataset
this script did not create, or an item that left the source, is never touched. No network, no cluster, no nodes. Also the
catalog itself (evals/catalog/datasets.json) and docs/DATASETS.md."""

import base64
import hashlib
import json
import re
import urllib.parse

import httpx
import pytest

from evals_support import ROOT, load, manifest, rows

ld = load("scripts/langfuse_datasets.py", "langfuse_datasets")
cat = load("scripts/datasets_catalog.py", "datasets_catalog")
push = load("scripts/langfuse_push.py", "langfuse_push")
KEYS = {"LANGFUSE_PUBLIC_KEY": "pk-dev", "LANGFUSE_SECRET_KEY": "sk-dev", "LANGFUSE_BASE_URL": "http://lf-dev.test"}


class FakeLangfuse:
    """Keeps datasets and items by name and id as the real one upserts; refuses unknown keys; notes every request."""

    def __init__(self, foreign=()):
        self.datasets, self.items, self.requests = {}, {}, []
        for name in foreign:
            self.datasets[name] = {"id": f"ds-{name}", "name": name, "description": "made by langfuse_push", "metadata": {"dataset": name}}

    def handler(self, request):
        self.requests.append(request)
        user, _, secret = base64.b64decode(request.headers.get("authorization", "Basic ")[6:]).decode().partition(":")
        if (user, secret) != ("pk-dev", "sk-dev"):
            return httpx.Response(401, json={"message": "Invalid credentials"})
        path, method = request.url.path, request.method
        raw = request.url.raw_path.decode()
        if path.startswith("/api/public/v2/datasets/") and method == "GET":
            name = urllib.parse.unquote(raw.split("/api/public/v2/datasets/")[1])
            return httpx.Response(200, json=self.datasets[name]) if name in self.datasets else httpx.Response(404, json={})
        if path == "/api/public/v2/datasets" and method == "POST":
            body = json.loads(request.content)
            self.datasets[body["name"]] = {"id": f"ds-{body['name']}", **body}
            return httpx.Response(200, json=self.datasets[body["name"]])
        if path == "/api/public/dataset-items" and method == "POST":
            body = json.loads(request.content)
            assert body["datasetName"] in self.datasets, "an item for a dataset that does not exist"
            self.items[body["id"]] = {"id": body["id"], "datasetName": body["datasetName"], "input": body.get("input"),
                                      "expectedOutput": body.get("expectedOutput"), "metadata": body.get("metadata"), "status": "ACTIVE"}
            return httpx.Response(200, json=self.items[body["id"]])
        if path == "/api/public/dataset-items" and method == "GET":
            query = urllib.parse.parse_qs(request.url.query.decode())
            mine = [i for i in self.items.values() if i["datasetName"] == query["datasetName"][0]]
            page, limit = int(query["page"][0]), int(query["limit"][0])
            return httpx.Response(200, json={"data": mine[(page - 1) * limit: page * limit],
                                             "meta": {"page": page, "limit": limit, "totalItems": len(mine), "totalPages": max(1, -(-len(mine) // limit))}})
        return httpx.Response(404, json={"message": f"no route {method} {path}"})

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    def writes(self):
        return [r for r in self.requests if r.method != "GET"]

    def item_posts(self):
        return [r for r in self.requests if r.method == "POST" and r.url.path == "/api/public/dataset-items"]


# ---- a small repo, a fake node and a fake cluster, with the sources an import reads ----

def write_repo(tmp_path):
    (tmp_path / "evals/datasets/ask-tool-use").mkdir(parents=True)
    (tmp_path / "corpus").mkdir()
    for name in ("manifest.json", "examples.jsonl"):
        (tmp_path / f"evals/datasets/ask-tool-use/{name}").write_bytes((ROOT / f"evals/datasets/ask-tool-use/{name}").read_bytes())
    corpus = [{"id": "a.core.01", "agent": "a", "category": "core", "turns": ["hi"], "expect": {"must": ["greets"], "must_not": []}, "version": "v", "looking": "x"},
              {"id": "a.core.02", "agent": "a", "category": "core", "turns": ["bye"], "expect": {"must": ["leaves"], "must_not": []}, "version": "v"}]
    (tmp_path / "corpus/a.jsonl").write_text("\n".join(json.dumps(r) for r in corpus) + "\n")
    return tmp_path


ROUTER = [{"query": "hi", "expected": "casual", "notes": "greeting", "ambiguous": False}, {"query": "write a parser", "expected": "code", "notes": "code", "ambiguous": False}]
PROMPTS = [{"id": "b01-1", "source": "val", "prompt": [{"role": "user", "content": "q1"}], "super_reply": "r1", "persona": "p"},
           {"id": "b01-2", "source": "heldout", "prompt": [{"role": "user", "content": "SECRET HELD-OUT"}], "super_reply": "r2", "persona": "p"},
           {"id": "b01-3", "source": "val", "prompt": [{"role": "user", "content": "q3"}], "super_reply": "r3", "persona": "p"}]


def fake_run(command):
    if command[0] == "git":
        return b"c0ffee0000000000000000000000000000000000\n"
    if command[0] == "ssh":
        assert command[5] == "spark1" and "eval_corpus.jsonl" in command[6]
        return ("\n".join(json.dumps(r) for r in ROUTER) + "\n").encode()
    if command[0] == "kubectl":
        return json.dumps({"data": {"prompts.json": json.dumps(PROMPTS)}}).encode()
    raise AssertionError(command)


def sources_for(root):
    return ld.Sources(root=root, run=fake_run)


def catalog_for(root, mutate=None):
    """A catalog with an entry per adapter, its digests pinned from what the fake sources serve."""
    sources = sources_for(root)
    specs = {
        "harness-ask-tool-use": dict(adapter="harness-examples", dataset="ask-tool-use@1/dev", name="ask-tool-use", version="1", split="dev",
                                     examples="evals/datasets/ask-tool-use/examples.jsonl", manifest="evals/datasets/ask-tool-use/manifest.json",
                                     sources=[{"kind": "repo", "node": "spark2", "path": "evals/datasets/ask-tool-use/*"}]),
        "harness-tuning-corpus": dict(adapter="harness-tuning-corpus", dataset="harness/tuning-corpus@2026-10-09/dev", version="2026-10-09", split="dev",
                                      sources=[{"kind": "repo", "node": "spark2", "path": "corpus/*.jsonl"}]),
        "nemoclaw-router-eval": dict(adapter="router-intent", dataset="nemoclaw/router-intent@1/dev", version="1", split="dev",
                                     sources=[{"kind": "ssh", "node": "spark1", "path": "~/nemoclaw/core/router/eval/eval_corpus.jsonl", "commit": "55dbd58"}]),
        "axis-helper-eval": dict(adapter="axis-helper-eval", dataset="axis/helper-eval@1/dev", version="1", split="dev",
                                 sources=[{"kind": "configmap", "node": "cluster", "namespace": "nemo-gym", "name": "axis-helper-eval-prompts", "key": "prompts.json"}]),
    }
    rows_of = {"harness-ask-tool-use": 16, "harness-tuning-corpus": 2, "nemoclaw-router-eval": 2, "axis-helper-eval": 2}
    entries = []
    for eid, spec in specs.items():
        files = {}
        for source in spec["sources"]:
            files.update(sources.read(source))
        spec["digest"], spec["rows"] = ld.digest_of(files), rows_of[eid]
        entries.append({"id": eid, "name": f"name of {eid}", "description": f"what {eid} is", "kind": "llm-eval", "nodes": ["spark2"], "paths": [], "format": "x",
                        "source": {}, "owner_project": "harness", "presence": "on-node",
                        "langfuse": {"status": "imported", "reason": "r", "datasets": [spec["dataset"]], "import": spec}})
    entries.append({"id": "big-set", "name": "a big set", "description": "tensors", "kind": "domain-data", "nodes": ["spark2"], "paths": [], "format": "npz",
                    "source": {}, "owner_project": "quantmodel", "presence": "on-node", "langfuse": {"status": "reference-only", "reason": "tensors"}})
    catalog = {"catalog_version": "t1", "datasets": entries}
    return mutate(catalog) if mutate else catalog


def run(tmp_path, fake, *argv, catalog=None):
    root = write_repo(tmp_path) if not (tmp_path / "corpus").exists() else tmp_path
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog or catalog_for(root)))
    lines = []
    code = ld.run(["--catalog", str(path), *argv], env=KEYS, client=fake.client(), sources=sources_for(root), say=lines.append)
    return code, "\n".join(lines)


# ---- payloads ----

def test_imports_create_the_datasets_with_the_marker_and_the_rows(tmp_path):
    fake = FakeLangfuse()
    code, said = run(tmp_path, fake)
    assert code == 0, said
    assert set(fake.datasets) == {"ask-tool-use@1/dev", "harness/tuning-corpus@2026-10-09/dev", "nemoclaw/router-intent@1/dev", "axis/helper-eval@1/dev", "catalog/spark-datasets"}
    for name, dataset in fake.datasets.items():
        assert dataset["metadata"]["created_by"] == "scripts/langfuse_datasets.py", name
    counts = {n: sum(1 for i in fake.items.values() if i["datasetName"] == n) for n in fake.datasets}
    assert counts == {"ask-tool-use@1/dev": 16, "harness/tuning-corpus@2026-10-09/dev": 2, "nemoclaw/router-intent@1/dev": 2, "axis/helper-eval@1/dev": 2,
                      "catalog/spark-datasets": 5}


def test_the_harness_set_has_the_items_langfuse_push_makes(tmp_path):
    """ask-tool-use@1/dev: the ids, inputs, expected outputs and the push's metadata are build_plan's; ours adds the provenance."""
    fake = FakeLangfuse()
    run(tmp_path, fake)
    ours = {i["id"]: i for i in fake.items.values() if i["datasetName"] == "ask-tool-use@1/dev"}
    man, dev = manifest("ask-tool-use"), [r for r in rows("ask-tool-use") if r["split"] == "dev"]
    result = {"dataset": "ask-tool-use", "dataset_version": man["version"], "split": "dev", "date": "2026-12-08T00:00:00Z", "revision": "x",
              "dataset_sha256": man["examples_sha256"], "examples": [{"id": r["id"], "kind": r["kind"]} for r in dev]}
    theirs = {i["id"]: i for i in push.build_plan(result, dataset=(man, rows("ask-tool-use")))["items"]}
    assert set(ours) == set(theirs) and len(ours) == 16
    for item_id, mine in ours.items():
        planned = theirs[item_id]
        assert mine["input"] == planned["input"] and mine["expectedOutput"] == planned["expected_output"]
        assert planned["metadata"].items() <= mine["metadata"].items()


def test_every_item_carries_its_provenance(tmp_path):
    fake = FakeLangfuse()
    run(tmp_path, fake)
    tool_file = (tmp_path / "evals/datasets/ask-tool-use/examples.jsonl").read_bytes()
    for item in fake.items.values():
        if item["datasetName"] == "catalog/spark-datasets":
            continue
        meta = item["metadata"]
        assert {"source_path", "node", "commit", "source_sha256", "row_id", "catalog_id"} <= set(meta), item["id"]
        assert meta["split"] == "dev"
    one = next(i for i in fake.items.values() if i["datasetName"] == "ask-tool-use@1/dev")
    assert one["metadata"]["source_sha256"] == hashlib.sha256(tool_file).hexdigest()
    assert one["metadata"]["source_path"] == "evals/datasets/ask-tool-use/examples.jsonl" and one["metadata"]["node"] == "spark2"
    assert one["metadata"]["commit"] == "c0ffee0000000000000000000000000000000000"
    router = next(i for i in fake.items.values() if i["datasetName"] == "nemoclaw/router-intent@1/dev")
    assert router["metadata"]["node"] == "spark1" and router["metadata"]["commit"] == "55dbd58"
    assert router["input"] == {"query": "hi"} and router["expectedOutput"] == {"intent": "casual"} and router["metadata"]["row_id"] == "r001"


def test_item_ids_are_langfuse_safe_and_unique(tmp_path):
    fake = FakeLangfuse()
    run(tmp_path, fake)
    assert all(re.fullmatch(r"[A-Za-z0-9._@-]{1,255}", i) for i in fake.items)
    assert len(fake.items) == 16 + 2 + 2 + 2 + 5
    assert "harness-tuning-corpus@2026-10-09.dev.a.core.01" in fake.items
    assert len(ld.safe_id("x" * 400)) <= 255 and ld.safe_id("a/b c") == "a-b-c"


def test_the_reference_dataset_has_an_item_per_catalog_entry(tmp_path):
    fake = FakeLangfuse()
    root = write_repo(tmp_path)
    catalog = catalog_for(root)
    run(tmp_path, fake, catalog=catalog)
    items = {i["id"]: i for i in fake.items.values() if i["datasetName"] == "catalog/spark-datasets"}
    assert set(items) == {f"spark-datasets.{e['id']}" for e in catalog["datasets"]}
    big = items["spark-datasets.big-set"]
    assert big["input"] == {"name": "a big set", "description": "tensors"} and big["expectedOutput"] is None
    assert big["metadata"]["id"] == "big-set" and big["metadata"]["langfuse"]["status"] == "reference-only" and big["metadata"]["catalog_version"] == "t1"
    assert not any("tensors" in json.dumps(i["input"]) for i in fake.items.values() if i["datasetName"] != "catalog/spark-datasets")


# ---- held-out rows ----

def test_held_out_rows_never_reach_langfuse(tmp_path):
    fake = FakeLangfuse()
    run(tmp_path, fake)
    sent = " ".join(r.content.decode() for r in fake.writes())
    assert "SECRET HELD-OUT" not in sent and "b01-2" not in sent
    held = {r["id"] for r in rows("ask-tool-use") if r["split"] == "heldout"}
    assert held and not any(h in sent for h in held)
    axis = [i for i in fake.items.values() if i["datasetName"] == "axis/helper-eval@1/dev"]
    assert sorted(i["metadata"]["row_id"] for i in axis) == ["b01-1", "b01-3"] and all(i["metadata"]["source_split"] == "val" for i in axis)


def test_only_dev_splits_are_accepted(tmp_path):
    root = write_repo(tmp_path)

    def heldout(catalog):
        spec = catalog["datasets"][0]["langfuse"]["import"]
        spec["split"], spec["dataset"] = "heldout", "ask-tool-use@1/heldout"
        return catalog
    with pytest.raises(SystemExit, match="only dev splits"):
        ld.build_imports(catalog_for(root, heldout), sources_for(root))


def test_an_item_that_is_not_a_dev_row_is_refused(tmp_path, monkeypatch):
    root = write_repo(tmp_path)

    def leaky(spec, files, meta_of):
        return [{"id": "x", "input": {}, "expected_output": None, "metadata": {"split": "heldout", "source_path": "a"}}]
    monkeypatch.setitem(ld.ADAPTERS, "router-intent", leaky)
    with pytest.raises(SystemExit, match="not a dev row"):
        ld.build_imports(catalog_for(root), sources_for(root))


# ---- idempotence, drift, ownership ----

def test_a_second_run_writes_nothing(tmp_path):
    fake = FakeLangfuse()
    run(tmp_path, fake)
    first = len(fake.item_posts())
    assert first == len(fake.items) > 0
    fake.requests.clear()
    code, said = run(tmp_path, fake)
    assert code == 0 and fake.writes() == [], said
    assert "0 to create, 0 to update" in said


def test_nothing_is_ever_deleted(tmp_path):
    fake = FakeLangfuse()
    run(tmp_path, fake)
    run(tmp_path, fake)
    assert not any(r.method == "DELETE" for r in fake.requests)


def test_a_changed_item_is_updated_and_a_stale_one_kept(tmp_path):
    fake = FakeLangfuse()
    run(tmp_path, fake)
    victim = next(i for i in fake.items.values() if i["datasetName"] == "nemoclaw/router-intent@1/dev")
    victim["expectedOutput"] = {"intent": "wrong"}
    fake.items["nemoclaw-router-intent@1.dev.r999"] = {"id": "nemoclaw-router-intent@1.dev.r999", "datasetName": "nemoclaw/router-intent@1/dev", "input": {}, "expectedOutput": None, "metadata": {}}
    fake.requests.clear()
    code, said = run(tmp_path, fake)
    assert code == 0 and len(fake.item_posts()) == 1
    assert fake.items[victim["id"]]["expectedOutput"] == {"intent": "casual"}
    assert "nemoclaw-router-intent@1.dev.r999" in fake.items and "kept, never deleted" in said


def test_a_dataset_this_script_did_not_create_is_left_alone(tmp_path):
    fake = FakeLangfuse(foreign=["ask-tool-use@1/dev"])
    fake.items["ask-tool-use@1.dev.theirs"] = {"id": "ask-tool-use@1.dev.theirs", "datasetName": "ask-tool-use@1/dev", "input": {"question": "q"}, "expectedOutput": None, "metadata": {}}
    code, said = run(tmp_path, fake)
    assert code == 0 and "left as it is" in said
    assert [i for i in fake.items.values() if i["datasetName"] == "ask-tool-use@1/dev"] == [fake.items["ask-tool-use@1.dev.theirs"]]
    assert fake.datasets["ask-tool-use@1/dev"]["description"] == "made by langfuse_push"
    assert not any(json.loads(r.content).get("datasetName") == "ask-tool-use@1/dev" or json.loads(r.content).get("name") == "ask-tool-use@1/dev" for r in fake.writes())


# ---- dry run, status, credentials ----

def test_a_dry_run_reads_and_writes_nothing(tmp_path):
    fake = FakeLangfuse()
    code, said = run(tmp_path, fake, "--dry-run")
    assert code == 0 and fake.writes() == [] and fake.items == {} and fake.datasets == {}
    assert "dry run" in said and "to create" in said and "ask-tool-use@1/dev" in said


def test_a_dry_run_against_existing_datasets_shows_what_would_change(tmp_path):
    fake = FakeLangfuse()
    run(tmp_path, fake)
    next(i for i in fake.items.values() if i["datasetName"] == "axis/helper-eval@1/dev")["input"] = {"messages": []}
    fake.requests.clear()
    code, said = run(tmp_path, fake, "--dry-run")
    assert fake.writes() == [] and "1 to update" in said


def test_without_keys_a_dry_run_prints_the_plan_and_sends_nothing(tmp_path):
    root = write_repo(tmp_path)
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog_for(root)))
    lines = []
    code = ld.run(["--catalog", str(path), "--dry-run"], env={}, client=httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail("a request"))),
                  sources=sources_for(root), say=lines.append)
    assert code == 0 and any("credentials NOT SET" in line for line in lines) and any("catalog/spark-datasets: 5 items" in line for line in lines)


def test_a_real_run_without_keys_stops(tmp_path):
    root = write_repo(tmp_path)
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog_for(root)))
    with pytest.raises(SystemExit, match="LANGFUSE_PUBLIC_KEY"):
        ld.run(["--catalog", str(path)], env={}, sources=sources_for(root), say=lambda *_: None)


def test_keys_are_never_printed(tmp_path):
    fake = FakeLangfuse()
    _, said = run(tmp_path, fake)
    assert "sk-dev" not in said and "pk-dev" not in said


def test_the_status_reads_back_counts_and_owners(tmp_path):
    fake = FakeLangfuse(foreign=["ask-retrieval@1/dev"])
    fake.items["r1"] = {"id": "r1", "datasetName": "ask-retrieval@1/dev", "input": {}, "expectedOutput": None, "metadata": {}}
    root = write_repo(tmp_path)
    catalog = catalog_for(root)
    catalog["datasets"].append({"id": "harness-ask-retrieval", "name": "n", "description": "d", "kind": "llm-eval", "nodes": ["spark2"], "paths": [], "format": "x", "source": {},
                                "owner_project": "harness", "presence": "on-node", "langfuse": {"status": "imported", "reason": "r", "datasets": ["ask-retrieval@1/dev"], "via": "scripts/langfuse_push.py"}})
    run(tmp_path, fake, catalog=catalog)
    fake.requests.clear()
    code, said = run(tmp_path, fake, "--status", catalog=catalog)
    assert code == 0 and fake.writes() == []
    assert re.search(r"ask-retrieval@1/dev\s+another tool\s+1 items", said)
    assert re.search(r"ask-tool-use@1/dev\s+this script\s+16 items", said)
    assert re.search(r"catalog/spark-datasets\s+this script\s+6 items", said)


def test_a_source_that_changed_is_refused(tmp_path):
    root = write_repo(tmp_path)
    catalog = catalog_for(root)
    (root / "corpus/a.jsonl").write_text((root / "corpus/a.jsonl").read_text() + json.dumps({"id": "a.core.03", "agent": "a", "category": "core", "turns": ["x"],
                                                                                            "expect": {"must": [], "must_not": []}}) + "\n")
    with pytest.raises(ld.SourceChanged, match="differs from the one the catalog pinned"):
        ld.build_imports(catalog, sources_for(root))


def test_a_failed_item_is_counted_and_the_run_fails(tmp_path):
    fake = FakeLangfuse()
    original = fake.handler

    def refusing(request):
        if request.method == "POST" and request.url.path == "/api/public/dataset-items" and "r001" in request.content.decode():
            return httpx.Response(400, json={"message": "no"})
        return original(request)
    fake.handler = refusing
    code, said = run(tmp_path, fake)
    assert code == 1 and "1 FAILED" in said


def test_bad_keys_end_the_run(tmp_path):
    root = write_repo(tmp_path)
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog_for(root)))
    fake = FakeLangfuse()
    with pytest.raises(SystemExit, match="keys are refused"):
        ld.run(["--catalog", str(path)], env={**KEYS, "LANGFUSE_SECRET_KEY": "wrong"}, client=fake.client(), sources=sources_for(root), say=lambda *_: None)


# ---- the sources ----

def test_the_ssh_reader_expands_home_remotely_and_caps_the_size():
    seen = []
    ld.Sources(root=ROOT, run=lambda c: seen.append(c) or b"x").read({"kind": "ssh", "node": "spark1", "path": "~/a b/c.jsonl"})
    command = seen[0]
    assert command[:5] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"] and command[5] == "spark1"
    assert '"$HOME"/' in command[-1] and "'a b/c.jsonl'" in command[-1] and f"-le {ld.MAX_SOURCE_BYTES}" in command[-1]


def test_a_repo_source_over_the_cap_is_refused(tmp_path, monkeypatch):
    (tmp_path / "big.jsonl").write_text("x" * 20)
    monkeypatch.setattr(ld, "MAX_SOURCE_BYTES", 10)
    with pytest.raises(ValueError, match="over 10 bytes"):
        ld.Sources(root=tmp_path, run=fake_run).read({"kind": "repo", "path": "big.jsonl"})


# ---- the catalog and its page ----

CATALOG = json.loads((ROOT / "evals/catalog/datasets.json").read_text(encoding="utf-8"))


def test_the_catalog_is_sound():
    assert cat.problems(CATALOG) == []
    assert len({e["id"] for e in CATALOG["datasets"]}) == len(CATALOG["datasets"]) >= 100


def test_the_page_is_what_the_catalog_renders():
    assert (ROOT / "docs/DATASETS.md").read_text(encoding="utf-8") == cat.render(CATALOG)


def test_the_catalog_covers_the_known_places():
    ids = {e["id"] for e in CATALOG["datasets"]}
    assert {"harness-ask-retrieval", "harness-ask-grounding", "harness-ask-tool-use", "harness-gtm-tasks", "harness-ask-trajectory", "resume-ask-p1",
            "qm-canonical-nfl", "tl-studies", "nyse-protected-sealed-evidence", "quantlay-odds", "hf-ultrachat-200k", "cluster-garage-s3", "cluster-dagster-assets",
            "axis-helper-eval", "nemoclaw-router-eval"} <= ids
    assert sum(1 for i in ids if i.startswith("nemogym-")) == 56
    assert {n for e in CATALOG["datasets"] for n in e["nodes"]} == {"spark1", "spark2", "spark3", "cluster"}


def test_the_imports_in_the_catalog_are_dev_only_and_pinned():
    imports = [e for e in CATALOG["datasets"] if (e["langfuse"] or {}).get("import")]
    assert {e["langfuse"]["import"]["dataset"] for e in imports} == {"ask-tool-use@1/dev", "harness/tuning-corpus@2026-10-09/dev", "nemoclaw/router-intent@1/dev",
                                                                      "axis/helper-eval@1/dev"}
    for e in imports:
        spec = e["langfuse"]["import"]
        assert spec["split"] == "dev" and spec["dataset"].endswith("/dev") and len(spec["digest"]) == 64
        assert not re.search(r"held|lockbox|sealed", e["id"])


def test_the_repo_sources_still_match_their_pinned_digests():
    """The two imports that read this checkout (the ssh and ConfigMap ones are checked when they run)."""
    for entry in CATALOG["datasets"]:
        spec = (entry["langfuse"] or {}).get("import")
        if not spec or any(s["kind"] != "repo" for s in spec["sources"]):
            continue
        files = {}
        for source in spec["sources"]:
            files.update(ld.Sources(root=ROOT).read(source))
        assert ld.digest_of(files) == spec["digest"], f"{entry['id']}: a source changed: rebuild the catalog and raise the version"
        planned = ld.build_imports({"datasets": [entry]}, ld.Sources(root=ROOT, run=lambda c: b""))[0]
        assert len(planned["items"]) == spec["rows"] == next(s["rows"] for s in entry["splits"] if s["name"] == "dev")


def test_held_out_sets_in_the_catalog_have_no_import_and_no_rows_in_the_plan():
    plans = ld.build_imports({"datasets": [e for e in CATALOG["datasets"] if e["id"] in ("harness-ask-tool-use", "harness-tuning-corpus")]}, ld.Sources(root=ROOT, run=lambda c: b""))
    held = {r["id"] for name in ("ask-retrieval", "ask-grounding", "ask-tool-use") for r in rows(name) if r["split"] == "heldout"}
    planned = json.dumps(plans)
    assert held and not any(h in planned for h in held)
    heldout_entries = [e for e in CATALOG["datasets"] if "heldout" in e["id"] or e["id"] in ("stateblock-phase9i-task-graph", "nyse-protected-sealed-evidence")]
    assert heldout_entries and all(e["langfuse"]["status"] != "imported" for e in heldout_entries)
    plan = ld.build_catalog_plan(CATALOG)
    assert len(plan["items"]) == len(CATALOG["datasets"]) and plan["dataset"]["name"] == "catalog/spark-datasets"
    assert max(len(json.dumps(i["metadata"])) for i in plan["items"]) < 20_000
