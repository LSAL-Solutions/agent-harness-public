#!/usr/bin/env python3
"""Link the datasets on the three Spark nodes into the self-hosted Langfuse (v4), from the catalog in evals/catalog/datasets.json.

    python scripts/langfuse_datasets.py --dry-run          # the plan against what Langfuse holds now: reads only, writes nothing
    python scripts/langfuse_datasets.py                    # create what is missing, update what changed, leave the rest
    python scripts/langfuse_datasets.py --status           # read back: each dataset's item count and who created it

Two things come out of the catalog:

    imports      the LLM eval sets whose catalog entry has `langfuse.import`: their DEV rows become a Langfuse dataset named
                 `<project>/<name>@<version>/<split>` (`harness/tuning-corpus@2026-10-09/dev`, `nemoclaw/router-intent@1/dev`);
                 the harness's own sets keep the bare `<name>@<version>/<split>` that scripts/langfuse_push.py uses, with the
                 same item ids (`ask-tool-use@1.dev.<example>`), so a later push upserts the same items. Each item has the
                 row's input and expected output, and as metadata its source path, node, commit, the sha256 of the source
                 file and the row's own id. Held-out rows are never read into an item: an adapter takes `dev` rows only and
                 `build_imports` refuses anything else.
    reference    ONE dataset, `catalog/spark-datasets`: an item per catalog entry (input: its name and description; metadata:
                 the catalog record), for every dataset on the nodes, imported or not. No rows of training data, corpora,
                 market, football or tensor sets go to Langfuse.

Idempotent and careful: an item is written only when it is missing or differs (an upsert on its id, so a second run writes
nothing); nothing is ever deleted (an item that left the source is reported as stale and kept); a dataset is touched only
when it carries this script's marker (`metadata.created_by`), so `ask-retrieval@1/dev` and `ask-grounding@1/dev`, which
scripts/langfuse_push.py made, and any dataset of another builder, are left as they are. A source that changed since the
catalog was built (its sha256 differs from the one pinned in the entry) is refused: rebuild the catalog and raise the version.

Keys: LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL, as scripts/langfuse_push.py takes them (the dev project;
this script has no held-out project and never sends held-out rows). Keys are never printed.

The endpoints, each checked against the generated client in the installed langfuse SDK (5.3.0, `langfuse/api/`):

    GET  api/public/v2/datasets/{name}   datasets/raw_client.py        404 when missing; the Dataset's `metadata` holds the marker
    POST api/public/v2/datasets          datasets/raw_client.py        CreateDatasetRequest: name, description, metadata (an upsert on name,
                                                                       so it is called only for a dataset this script made)
    GET  api/public/v2/datasets          datasets/raw_client.py        page, limit: PaginatedDatasets {data, meta} (--status)
    GET  api/public/dataset-items        dataset_items/raw_client.py   datasetName, page, limit: PaginatedDatasetItems {data, meta.totalItems}
    POST api/public/dataset-items        dataset_items/raw_client.py   CreateDatasetItemRequest: datasetName, id, input, expectedOutput,
                                                                       metadata; "upserted on their id", ids unique per project and at most
                                                                       255 characters
"""

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import langfuse_push as lp  # noqa: E402  (the client, the keys, and the item ids of the harness's own datasets)

ROOT = HERE.parent
CATALOG = ROOT / "evals" / "catalog" / "datasets.json"
CREATED_BY = "scripts/langfuse_datasets.py"
CATALOG_DATASET = "catalog/spark-datasets"
PAGE = 100
MAX_SOURCE_BYTES = 5_000_000
ID_LIMIT = 255


class SourceChanged(Exception):
    """A source's digest differs from the one the catalog pinned."""


# ---- ids, digests ----

def safe_id(text):
    """A dataset item id: the characters Langfuse ids and langfuse_push's ids use, at most 255 of them."""
    made = re.sub(r"[^A-Za-z0-9._@-]", "-", text)
    return made if len(made) <= ID_LIMIT else made[:200] + hashlib.sha256(made.encode()).hexdigest()[:32]


def sha256_of(data):
    return hashlib.sha256(data).hexdigest()


def digest_of(files):
    """The digest a catalog entry pins for its source: sha256 over `name sha256` lines, names sorted."""
    lines = "\n".join(f"{name} {sha256_of(data)}" for name, data in sorted(files.items()))
    return sha256_of(lines.encode("utf-8"))


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


# ---- reading the sources: the repo checkout, a file on another node, a ConfigMap ----

class Sources:
    """Reads the files an import names. `root` is the repo checkout (the harness's own files); `run` runs a command and
    returns its stdout bytes (ssh for another node, kubectl for a ConfigMap): tests replace it."""

    def __init__(self, root=ROOT, run=None):
        self.root, self.run = Path(root), run or self._run

    @staticmethod
    def _run(command):
        done = subprocess.run(command, capture_output=True, check=False, timeout=60)
        if done.returncode != 0:
            raise RuntimeError(f"{command[0]} failed ({done.returncode}): {done.stderr.decode('utf-8', 'replace')[:200]}")
        return done.stdout

    def commit_of(self, path):
        """The last commit that touched `path` in the checkout."""
        try:
            out = self.run(["git", "-C", str(self.root), "log", "-1", "--format=%H", "--", path])
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return None
        return out.decode().strip() or None

    def read(self, source):
        """`{name: bytes}` of one source spec: kind repo (a path or glob under the checkout), ssh (node, path) or
        configmap (namespace, name, key). Refuses a file over MAX_SOURCE_BYTES."""
        kind = source["kind"]
        if kind == "repo":
            paths = sorted(self.root.glob(source["path"]))
            if not paths:
                raise FileNotFoundError(f"{source['path']} matches nothing under {self.root}")
            out = {}
            for p in paths:
                if p.stat().st_size > MAX_SOURCE_BYTES:
                    raise ValueError(f"{p} is over {MAX_SOURCE_BYTES} bytes")
                out[str(p.relative_to(self.root))] = p.read_bytes()
            return out
        if kind == "ssh":
            path = source["path"]
            quoted = '"$HOME"/' + shlex.quote(path[2:]) if path.startswith("~/") else shlex.quote(path)
            script = f'test "$(stat -c %s {quoted})" -le {MAX_SOURCE_BYTES} && cat {quoted}'
            data = self.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", source["node"], script])
            return {path: data}
        if kind == "configmap":
            raw = self.run(["kubectl", "--request-timeout=20s", "-n", source["namespace"], "get", "configmap", source["name"], "-o", "json"])
            value = json.loads(raw)["data"][source["key"]]
            return {f"{source['name']}/{source['key']}": value.encode("utf-8")}
        raise ValueError(f"unknown source kind {kind!r}")


def provenance(source, name, data, sources):
    """The metadata every imported row carries about its source file."""
    commit = source.get("commit")
    if commit is None and source["kind"] == "repo":
        commit = sources.commit_of(name)
    return {"source_path": name if source["kind"] == "repo" else f"{source.get('node') or 'cluster'}:{name}",
            "node": source.get("node", "spark2"), "commit": commit, "source_sha256": sha256_of(data)}


# ---- adapters: source files to items (dev rows only) ----

def _jsonl(data):
    return [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]


def harness_examples(spec, files, meta_of):
    """The harness's own `evals/datasets/<name>/examples.jsonl`: the items langfuse_push.build_plan makes (same ids, input,
    expected output and metadata), for the rows of the split, plus the source's provenance."""
    name, version, split = spec["name"], spec["version"], spec["split"]
    manifest = json.loads(files[spec["manifest"]].decode("utf-8"))
    path = spec["examples"]
    items = []
    for row in _jsonl(files[path]):
        if row.get("split") != split:
            continue
        source = row.get("source") if isinstance(row.get("source"), dict) else {"origin": row.get("source")}
        inputs = row["inputs"]
        reference = row.get("reference")
        items.append({
            "id": lp.item_id_of({"dataset": name, "dataset_version": version, "split": split}, row["id"]),
            "input": {"question": inputs["question"], **({"looking": inputs["looking"]} if inputs.get("looking") else {})},
            "expected_output": reference or None,
            "metadata": {k: v for k, v in {"kind": row.get("kind"), "source": source, "split": split, "example_id": row["id"],
                                           "dataset": name, "dataset_version": version, "dataset_sha256": manifest.get("examples_sha256"),
                                           **meta_of(path), "row_id": row["id"]}.items() if v is not None}})
    return items


def tuning_corpus(spec, files, meta_of):
    """corpus/<agent>.jsonl: turns in, the reviewer's must / must_not out. All of it is dev: the tuning loop has seen it."""
    items = []
    for path in sorted(files):
        if not path.endswith(".jsonl"):
            continue
        for row in _jsonl(files[path]):
            extra = {k: row[k] for k in ("checks", "writes_memory", "skip") if k in row}
            items.append({"id": safe_id(f"{spec['dataset'].split('@')[0]}@{spec['version']}.{spec['split']}.{row['id']}"),
                          "input": {"turns": row["turns"], **({"looking": row["looking"]} if row.get("looking") else {})},
                          "expected_output": row["expect"],
                          "metadata": {"agent": row["agent"], "category": row["category"], "split": spec["split"], "version": row.get("version"),
                                       **extra, **meta_of(path), "row_id": row["id"]}})
    return items


def router_intent(spec, files, meta_of):
    """nemoclaw's router eval corpus: a query and the intent the router should pick. There is no held-out part, and the
    file has no ids: a row's id is its line number."""
    (path, data), = files.items()
    items = []
    for number, row in enumerate(_jsonl(data), start=1):
        row_id = f"r{number:03d}"
        items.append({"id": safe_id(f"{spec['dataset'].split('@')[0]}@{spec['version']}.{spec['split']}.{row_id}"),
                      "input": {"query": row["query"]}, "expected_output": {"intent": row["expected"]},
                      "metadata": {"notes": row.get("notes"), "ambiguous": row.get("ambiguous"), "split": spec["split"], "line": number,
                                   **meta_of(path), "row_id": row_id}})
    return items


def axis_helper_eval(spec, files, meta_of):
    """axis-helper-eval-prompts: conversations ending on a student turn, with the reply Super gave. Only `source: val` rows
    (the dev part) are read; the `heldout` rows are dropped here and never reach an item."""
    (path, data), = files.items()
    items = []
    for row in json.loads(data.decode("utf-8")):
        if row.get("source") != "val":
            continue
        items.append({"id": safe_id(f"{spec['dataset'].split('@')[0]}@{spec['version']}.{spec['split']}.{row['id']}"),
                      "input": {"messages": row["prompt"]},
                      "expected_output": {"reply": row.get("super_reply"), "note": "a reply Super gave, not a gold answer"},
                      "metadata": {"persona": row.get("persona"), "split": spec["split"], "source_split": row["source"], **meta_of(path),
                                   "row_id": row["id"]}})
    return items


ADAPTERS = {"harness-examples": harness_examples, "harness-tuning-corpus": tuning_corpus, "router-intent": router_intent,
            "axis-helper-eval": axis_helper_eval}
HELD_OUT = re.compile(r"held[-_ ]?out|lockbox|sealed", re.IGNORECASE)


# ---- the plan: what the catalog says should be in Langfuse ----

def read_catalog(path=CATALOG):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dataset_record(name, description, entry_id, version, split, digest):
    return {"name": name, "description": description[:500],
            "metadata": {"created_by": CREATED_BY, "catalog": "evals/catalog/datasets.json", "catalog_id": entry_id,
                         "version": version, "split": split, "source_digest": digest}}


def build_imports(catalog, sources, only=None):
    """`[plan]` for each catalog entry with a `langfuse.import`: `{dataset, items, entry}`. A source whose digest differs
    from the pinned one raises SourceChanged. A plan with a non-dev split, or an item whose metadata says it is not dev,
    is refused: held-out rows are never imported."""
    plans = []
    for entry in catalog["datasets"]:
        spec = (entry.get("langfuse") or {}).get("import")
        if not spec or (only and spec["dataset"] != only and entry["id"] != only):
            continue
        if spec["split"] != "dev" or not spec["dataset"].endswith("/dev"):
            raise SystemExit(f"{entry['id']}: only dev splits are imported (split {spec['split']!r}, dataset {spec['dataset']!r})")
        files = {}
        by_file = {}
        for source in spec["sources"]:
            for name, data in sources.read(source).items():
                files[name] = data
                by_file[name] = provenance(source, name, data, sources)
        if digest_of(files) != spec["digest"]:
            raise SourceChanged(f"{entry['id']}: the source differs from the one the catalog pinned ({digest_of(files)[:12]} != "
                                f"{spec['digest'][:12]}): rebuild the catalog and raise the version")
        adapter = ADAPTERS[spec["adapter"]]
        items = adapter(spec, files, lambda name, by_file=by_file, entry=entry: {**by_file[name], "catalog_id": entry["id"]})
        for item in items:
            if item["metadata"].get("split") != "dev" or HELD_OUT.search(item["metadata"].get("source_path", "")):
                raise SystemExit(f"{entry['id']}: item {item['id']} is not a dev row: held-out rows are never imported")
        if len(items) != spec["rows"]:
            raise SourceChanged(f"{entry['id']}: {len(items)} dev rows, the catalog says {spec['rows']}")
        description = f"{entry['name']}: {entry['description']} (dev split, {len(items)} rows; imported from the catalog entry {entry['id']})"
        plans.append({"dataset": dataset_record(spec["dataset"], description, entry["id"], spec["version"], spec["split"], spec["digest"]),
                      "items": items, "entry": entry["id"]})
    return plans


def build_catalog_plan(catalog):
    """The one reference dataset: an item per catalog entry (input: name and description; metadata: the record)."""
    items = [{"id": safe_id(f"spark-datasets.{entry['id']}"), "input": {"name": entry["name"], "description": entry["description"]},
              "expected_output": None, "metadata": {**entry, "catalog_version": catalog.get("catalog_version")}}
             for entry in catalog["datasets"]]
    description = (f"Every dataset on spark1, spark2 and spark3 and in the cluster ({len(items)} entries, catalog "
                   f"{catalog.get('catalog_version')}): one item each, the catalog record as metadata. Reference only: no rows.")
    return {"dataset": dataset_record(CATALOG_DATASET, description, "catalog", catalog.get("catalog_version"), None, None),
            "items": items, "entry": "catalog"}


# ---- the server ----

def _items_of(lf, name):
    """`{id: item}` of a dataset's items in Langfuse, or None when the dataset has none yet (a 404)."""
    found, page = {}, 1
    while True:
        response = lf.call("GET", f"/api/public/dataset-items?datasetName={quote(name, safe='')}&page={page}&limit={PAGE}")
        if response.status_code == 404:
            return found
        body = lp._settled(response, f"listing the items of {name}")
        body = lp._body(body)
        for item in body.get("data") or []:
            found[item["id"]] = item
        if page >= int((body.get("meta") or {}).get("totalPages") or 1):
            return found
        page += 1


def _same(planned, existing):
    """Does the item in Langfuse hold what the plan says (its input, expected output and metadata)?"""
    return (compact(planned["input"]) == compact(existing.get("input"))
            and compact(planned["expected_output"]) == compact(existing.get("expectedOutput"))
            and compact(planned["metadata"]) == compact(existing.get("metadata")))


def apply_plan(plan, lf, dry_run, say=print):
    """Bring one dataset to the plan. Returns `{dataset, state, created, updated, unchanged, failed, stale, items_in_langfuse}`.
    A dataset that exists without this script's marker is left alone (`state: foreign`)."""
    name, record = plan["dataset"]["name"], plan["dataset"]
    report = {"dataset": name, "state": None, "created": 0, "updated": 0, "unchanged": 0, "failed": 0, "stale": 0, "notes": []}
    found = lf.call("GET", f"/api/public/v2/datasets/{quote(name, safe='')}")
    existing = None
    if found.status_code == 404:
        report["state"] = "create"
        if not dry_run:
            lp._settled(lf.call("POST", "/api/public/v2/datasets", json=record), f"creating the dataset {name}")
    else:
        existing = lp._body(lp._settled(found, f"reading the dataset {name}"))
        if (existing.get("metadata") or {}).get("created_by") != CREATED_BY:
            report["state"] = "foreign"
            report["notes"].append("exists and was not created by this script: left as it is")
            return report
        drift = existing.get("description") != record["description"] or compact(existing.get("metadata")) != compact(record["metadata"])
        report["state"] = "update" if drift else "exists"
        if drift and not dry_run:
            lp._settled(lf.call("POST", "/api/public/v2/datasets", json=record), f"updating the dataset {name}")
    have = _items_of(lf, name) if existing is not None else {}
    for item in plan["items"]:
        current = have.get(item["id"])
        if current is not None and _same(item, current):
            report["unchanged"] += 1
            continue
        report["updated" if current is not None else "created"] += 1
        if dry_run:
            continue
        body = {"datasetName": name, "id": item["id"], "input": item["input"], "metadata": item["metadata"],
                **({"expectedOutput": item["expected_output"]} if item["expected_output"] is not None else {})}
        try:
            response = lf.call("POST", "/api/public/dataset-items", json=body)
        except lp.Failed as error:
            response = None
            report["notes"].append(str(error))
        if response is None or response.status_code >= 400:
            report["failed"] += 1
            report["updated" if current is not None else "created"] -= 1
            if response is not None:
                report["notes"].append(f"item {item['id']}: {lp._said(response)}")
    report["stale"] = len(set(have) - {i["id"] for i in plan["items"]})
    if report["stale"]:
        report["notes"].append(f"{report['stale']} items in Langfuse are not in the source any more: kept, never deleted")
    return report


def read_back(lf, name):
    """The item count Langfuse reports for a dataset (`meta.totalItems`), or None when it has no such dataset."""
    if lf.call("GET", f"/api/public/v2/datasets/{quote(name, safe='')}").status_code == 404:
        return None
    response = lf.call("GET", f"/api/public/dataset-items?datasetName={quote(name, safe='')}&page=1&limit=1")
    return int((lp._body(lp._settled(response, f"counting the items of {name}")).get("meta") or {}).get("totalItems") or 0)


def describe(plan):
    items = plan["items"]
    return f"{plan['dataset']['name']}: {len(items)} items" + (f" (e.g. {items[0]['id']})" if items else "")


def known_names(catalog):
    """Every Langfuse dataset the catalog talks about: the ones it imports, the ones scripts/langfuse_push.py made, the reference one."""
    names = [CATALOG_DATASET]
    for entry in catalog["datasets"]:
        lf_info = entry.get("langfuse") or {}
        names += [lf_info["import"]["dataset"]] if lf_info.get("import") else list(lf_info.get("datasets") or [])
    return sorted(dict.fromkeys(names))


def status(lf, catalog, say=print):
    """Read-only: each known dataset, whether it exists, who made it, how many items."""
    rows = []
    for name in known_names(catalog):
        response = lf.call("GET", f"/api/public/v2/datasets/{quote(name, safe='')}")
        if response.status_code == 404:
            rows.append((name, "missing", None))
            continue
        body = lp._body(lp._settled(response, f"reading the dataset {name}"))
        by = "this script" if (body.get("metadata") or {}).get("created_by") == CREATED_BY else "another tool"
        rows.append((name, by, read_back(lf, name)))
    for name, by, count in rows:
        say(f"  {name:48s} {by:12s} {'-' if count is None else count} items")
    return rows


# ---- the command ----

def run(argv=None, env=None, client=None, sources=None, catalog_path=CATALOG, say=print):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="read what Langfuse holds, print what would be created or changed, write nothing")
    p.add_argument("--only", choices=("imports", "catalog"), help="just the imported eval sets, or just the reference dataset")
    p.add_argument("--dataset", help="one dataset (a Langfuse name or a catalog id)")
    p.add_argument("--status", action="store_true", help="read back: the known datasets, who made them, their item counts")
    p.add_argument("--catalog", default=str(catalog_path))
    args = p.parse_args(argv)
    catalog = read_catalog(args.catalog)
    sources = sources or Sources()
    try:
        public_key, secret_key, base_url, label = lp.settings("dev", env)
    except SystemExit as missing:
        if args.dry_run:
            say(f"credentials NOT SET ({missing.code}): showing the plan without reading Langfuse")
            public_key = None
        else:
            raise
    plans = []
    if args.only != "catalog" and not args.status:
        plans += build_imports(catalog, sources, only=args.dataset)
    if args.only != "imports" and not args.status and args.dataset in (None, CATALOG_DATASET, "catalog"):
        plans.append(build_catalog_plan(catalog))
    if public_key is None:
        for plan in plans:
            say(f"  {describe(plan)}")
        return 0
    lf = lp.Langfuse(base_url, public_key, secret_key, client)
    say(f"{label} at {base_url}" + (" (dry run: reads only, nothing is written)" if args.dry_run else ""))
    try:
        if args.status:
            status(lf, catalog, say)
            return 0
        failures, totals = 0, Counter()
        for plan in plans:
            report = apply_plan(plan, lf, args.dry_run, say)
            say(f"  {describe(plan)}")
            say(f"    {report['state']}: {report['created']} to create, {report['updated']} to update, {report['unchanged']} unchanged"
                + (f", {report['failed']} FAILED" if report["failed"] else "") + (f", {report['stale']} stale" if report["stale"] else ""))
            for note in report["notes"][:5]:
                say(f"    note: {note}")
            failures += report["failed"]
            totals.update({k: report[k] for k in ("created", "updated", "unchanged", "failed")})
            if not args.dry_run and report["state"] != "foreign":
                say(f"    read back: {read_back(lf, plan['dataset']['name'])} items in Langfuse (plan {len(plan['items'])})")
        say(f"  total: {dict(totals)}")
        return 1 if failures else 0
    except lp.Failed as error:
        raise SystemExit(f"Langfuse at {lf.base} could not be reached: {error}") from None


def main(argv=None):
    try:
        return run(argv)
    except SourceChanged as changed:
        print(changed, file=sys.stderr)
        return 2
    except SystemExit as stop:
        if stop.code not in (None, 0):
            print(stop.code, file=sys.stderr)
            return 2
        return 0


if __name__ == "__main__":
    sys.exit(main())
