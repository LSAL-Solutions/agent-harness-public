#!/usr/bin/env python3
"""Check evals/catalog/datasets.json and write docs/DATASETS.md from it.

    python scripts/datasets_catalog.py            # validate the catalog, rewrite docs/DATASETS.md
    python scripts/datasets_catalog.py --check    # validate, and fail when docs/DATASETS.md is not what the catalog renders

The catalog is a snapshot of the three Spark nodes and the cluster (a read-only census: directory counts, sizes, sampled field
names, never row contents; made 2026-12-08 with scripts/dataset_scan.py). docs/DATASETS.md is generated from it, so the two cannot
disagree. scripts/langfuse_datasets.py reads the same JSON to link the datasets into Langfuse. Standard library only.
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "evals" / "catalog" / "datasets.json"
DOC = ROOT / "docs" / "DATASETS.md"
KINDS = ("llm-eval", "llm-train", "corpus", "domain-data", "model-artifact", "other")
STATUSES = ("imported", "reference-only", "not-imported")
NODES = ("spark1", "spark2", "spark3", "cluster")
REQUIRED = ("id", "name", "description", "kind", "nodes", "paths", "format", "source", "owner_project", "langfuse", "presence")
DATASET_NAME = re.compile(r"^(?:[a-z0-9-]+/)?[a-z0-9-]+@[A-Za-z0-9._-]+/dev$")


def problems(catalog):
    """What is wrong with a catalog, as a list of sentences (empty when it is sound)."""
    found, seen = [], set()
    for entry in catalog["datasets"]:
        eid = entry.get("id", "?")
        found += [f"{eid}: no {key}" for key in REQUIRED if key not in entry]
        if eid in seen:
            found.append(f"{eid}: duplicate id")
        seen.add(eid)
        if entry.get("kind") not in KINDS:
            found.append(f"{eid}: kind {entry.get('kind')!r} is not one of {KINDS}")
        info = entry.get("langfuse") or {}
        if info.get("status") not in STATUSES:
            found.append(f"{eid}: langfuse status {info.get('status')!r} is not one of {STATUSES}")
        if not info.get("reason"):
            found.append(f"{eid}: langfuse has no reason")
        found += [f"{eid}: node {n!r} is unknown" for n in entry.get("nodes", []) if n not in NODES]
        spec = info.get("import")
        if info.get("status") == "imported" and not (spec or info.get("via")):
            found.append(f"{eid}: imported but neither an import spec nor the tool that pushed it")
        if spec:
            if not DATASET_NAME.match(spec["dataset"]) or spec["split"] != "dev":
                found.append(f"{eid}: import {spec['dataset']!r} must be a dev split named <project>/<name>@<version>/dev")
            if re.search(r"held[-_ ]?out|lockbox|sealed", eid + " " + spec["dataset"]):
                found.append(f"{eid}: a held-out set must not have an import")
            if info["status"] != "imported" or spec["dataset"] not in info.get("datasets", []):
                found.append(f"{eid}: import spec and status disagree")
            if not re.fullmatch(r"[0-9a-f]{64}", spec.get("digest", "")) or not isinstance(spec.get("rows"), int):
                found.append(f"{eid}: import has no pinned digest or row count")
    return found


# ---- rendering ----

def human(n):
    if n is None:
        return "-"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def fields_of(sample, limit=12):
    fields = sample.get("fields")
    if isinstance(fields, list):
        shown = ", ".join(f"`{f}`" for f in fields[:limit])
        extra = (sample.get("field_count") or len(fields)) - min(limit, len(fields))
        return shown + (f" (+{extra} more)" if extra > 0 else "")
    if isinstance(fields, dict):
        return f"a list of {fields.get('list_len')} items: {', '.join(map(str, fields.get('item_fields') or []))}"
    return str(fields)


def render(catalog):
    entries = catalog["datasets"]
    summary = catalog["summary"]
    kinds = [k for k in KINDS if any(e["kind"] == k for e in entries)]
    out = [
        "# Datasets on the Spark nodes",
        "",
        f"A catalog of every dataset on spark1, spark2 and spark3 and in the cluster, as of {catalog['generated']}: "
        f"{summary['entries']} entries, one per dataset (a directory family, not a file). The machine-readable copy is "
        "[evals/catalog/datasets.json](../evals/catalog/datasets.json); this page is generated from it "
        "(`python scripts/datasets_catalog.py`), and `scripts/langfuse_datasets.py` links it into Langfuse.",
        "",
        "It was made by a read-only census: file counts, sizes and modification times from directory listings, field names "
        "from parquet footers, the first line of a jsonl, json keys and csv headers, and a hash only for the small eval sets. "
        "No data was moved, copied or modified; nothing sealed was opened.",
        "",
        "## At a glance",
        "",
        "Entries by kind and node (an entry on two nodes counts under both):",
        "",
        "| Kind | " + " | ".join(NODES) + " | entries |",
        "|---|" + "---:|" * (len(NODES) + 1),
    ]
    for kind in kinds:
        row = [sum(1 for e in entries if e["kind"] == kind and n in e["nodes"]) for n in NODES]
        out.append(f"| {kind} | " + " | ".join(map(str, row)) + f" | {sum(1 for e in entries if e['kind'] == kind)} |")
    totals = [sum(1 for e in entries if n in e["nodes"]) for n in NODES]
    out += [f"| **all** | " + " | ".join(f"**{t}**" for t in totals) + f" | **{len(entries)}** |", "",
            "`cluster` is ConfigMaps, volumes, Garage S3, Dagster and the nemo-gym catalog: things that are not a directory on a node. "
            "The 56 nemo-gym entries are *declared* there, with no proof they were fetched.", ""]
    status = Counter(e["langfuse"]["status"] for e in entries)
    out += ["Langfuse: " + ", ".join(f"**{n}** {s}" for s, n in sorted(status.items())) + ".", "",
            "The largest entries (sizes are the sum over the listed paths, copies included):", "",
            "| Entry | Size | Nodes | Kind |", "|---|---:|---|---|"]
    for e in summary["largest"]:
        full = next(x for x in entries if x["id"] == e["id"])
        out.append(f"| `{e['id']}` | {e['size']} | {', '.join(e['nodes'])} | {full['kind']} |")
    out += ["", "## What is in Langfuse", ""]
    imported = [e for e in entries if e["langfuse"]["status"] == "imported"]
    out += ["Project `agent-harness` at https://langfuse.ctechgrp.com. Only the **dev** rows of labelled LLM eval sets are imported "
            "(question or conversation in, expected output beside it); every other dataset is reference only.", "",
            "| Langfuse dataset | Dev rows | Catalog entry | Made by |", "|---|---:|---|---|"]
    for e in imported:
        info = e["langfuse"]
        spec = info.get("import")
        dev = next((s["rows"] for s in (e.get("splits") or []) if s["name"] == "dev"), None)
        out.append(f"| `{info['datasets'][0]}` | {spec['rows'] if spec else dev} | `{e['id']}` | "
                   f"{'scripts/langfuse_datasets.py' if spec else info.get('via', '-')} |")
    out += [f"| `catalog/spark-datasets` | {len(entries)} | all entries | scripts/langfuse_datasets.py |", "",
            "`catalog/spark-datasets` holds one item per catalog entry above: its input is the name and description, its metadata is "
            "the catalog record. It can be browsed in Langfuse and linked to experiments later; it holds no rows of any dataset.", "",
            "**Held-out, not imported** (reserved for the separate held-out project, which does not exist yet):", ""]
    for e in entries:
        for s in e.get("splits") or []:
            if s["langfuse"].startswith("held-out"):
                out.append(f"- `{e['id']}`: {s['name']}" + (f", {s['rows']} rows" if s.get("rows") else ""))
    out += ["", "**Ids and names.** `<project>/<name>@<version>/<split>` for what this script imports (`harness/tuning-corpus@2026-10-09/dev`, "
            "`nemoclaw/router-intent@1/dev`, `axis/helper-eval@1/dev`); the harness's own sets keep the bare `<name>@<version>/<split>` "
            "that `scripts/langfuse_push.py` uses, with the same item ids, so a later push upserts the same items. `ask-retrieval@1/dev` "
            "and `ask-grounding@1/dev` were pushed by that script and are left as they are. Item metadata: source path, node, commit, sha256 "
            "of the source file, the row's own id.", "", "## Findings", ""]
    out += [f"- {f}" for f in catalog["findings"]]
    for kind in kinds:
        group = [e for e in entries if e["kind"] == kind]
        out += ["", f"## {kind} ({len(group)})", ""]
        small = [e for e in group if e["id"].startswith("nemogym-")]
        full = [e for e in group if not e["id"].startswith("nemogym-")]
        for e in full:
            out += render_entry(e)
        if small:
            out += ["", "Declared in the nemo-gym catalog (`infra apps/nemo-gym/base/datasets/catalog.json`), to be fetched into the datalake's "
                    "`datasets-raw` bucket at a pinned revision. Not verified on any node.", "",
                    "| Hugging Face repo | Revision | Licence | Use | Category | Langfuse |", "|---|---|---|---|---|---|"]
            for e in small:
                src = e["source"]
                out.append(f"| `{src['repo']}` | `{src['commit'][:12]}` | {cell(src['license'])} | {e['splits'][0]['name']} | "
                           f"{(e.get('notes') or '').split(';')[0].replace('category ', '')} | {e['langfuse']['status']} |")
    out += ["", "## Cluster volumes", "", "Persistent volume claims (`kubectl get pvc -A`); sizes are the claims, not use.", "",
            "| Namespace | Volume | Size | Class | Role |", "|---|---|---:|---|---|"]
    out += [f"| {v['namespace']} | `{v['name']}` | {v['size']} | {v['storage_class']} | {cell(v['role'])} |" for v in catalog["cluster_volumes"]]
    out += ["", "## Looked at and not a dataset", "", "| Where | What |", "|---|---|"]
    out += [f"| {n['node']} `{cell(n['path'])}` | {cell(n['what'])} |" for n in catalog["not_datasets"]]
    out += ["", "## Could not reach", ""]
    out += [f"- **{u['what']}**: {u['why']}." for u in catalog["unreachable"]]
    out += ["", "## Refreshing", "",
            "Run the census again (`python scripts/dataset_scan.py census` and `peek` over ssh, read-only, niced), update the entries, and "
            "bump `catalog_version` in the JSON. `python scripts/datasets_catalog.py` rewrites this page; "
            "`python scripts/langfuse_datasets.py --dry-run` shows what would change in Langfuse. An import pins the sha256 of its source: "
            "when a source changes the script refuses it until the catalog and the dataset version are raised.", ""]
    return "\n".join(out)


def render_entry(e):
    info = e["langfuse"]
    size = human(e.get("size_bytes"))
    head = f"### `{e['id']}`: {e['name']}"
    lines = ["", head, "", e["description"], ""]
    lines.append(f"- **Kind** {e['kind']}" + (f" ({e['domain']})" if e.get("domain") else "") + f"; **owner** {e['owner_project']}; **nodes** {', '.join(e['nodes'])}"
                 + f"; **size** {size}" + (f", {e['files']:,} files" if e.get("files") else "") + (f", {e['rows']:,} rows" if e.get("rows") is not None else "")
                 + (f"; **last modified** {e['last_modified']}" if e.get("last_modified") else ""))
    for p in e["paths"]:
        extra = ", ".join(x for x in (human(p["size_bytes"]) if p.get("size_bytes") else "", f"{p['files']:,} files" if p.get("files") else "", p.get("last_modified") or "") if x)
        lines.append(f"- **Path** {p['node']} `{p['path']}`" + (f" ({extra})" if extra else "") + (" (missing)" if p.get("missing") else ""))
    lines.append(f"- **Format** {e['format']}")
    for s in e.get("schema_sample") or []:
        lines.append(f"- **Fields** `{s['file']}`" + (f" ({s['rows']:,} rows)" if s.get("rows") is not None else "") + f": {fields_of(s)}")
    src = e["source"]
    lines.append(f"- **Source** {src.get('origin', '-')}" + (f"; commit `{src['commit'][:12]}`" if src.get("commit") else "") + (f"; licence {src['license']}" if src.get("license") else ""))
    if e.get("splits"):
        lines.append("- **Splits** " + "; ".join(f"{s['name']}" + (f" {s['rows']:,}" if s.get("rows") is not None else "") + f" ({s['langfuse']})" for s in e["splits"]))
    if e.get("sha256"):
        lines.append("- **sha256** " + "; ".join(f"`{k}` {v[:16]}…" for k, v in e["sha256"].items()))
    if e.get("notes"):
        lines.append(f"- **Note** {e['notes']}")
    lines.append(f"- **Langfuse** {info['status']}" + (f" as {', '.join(f'`{d}`' for d in info['datasets'])}" if info.get("datasets") else "") + f": {info['reason']}")
    return lines


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="write nothing; fail when the catalog is unsound or the page is stale")
    args = p.parse_args(argv)
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    bad = problems(catalog)
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 1
    text = render(catalog)
    if args.check:
        if not DOC.is_file() or DOC.read_text(encoding="utf-8") != text:
            print(f"{DOC.relative_to(ROOT)} is not what the catalog renders: run python scripts/datasets_catalog.py", file=sys.stderr)
            return 1
        return 0
    DOC.write_text(text, encoding="utf-8")
    print(f"wrote {DOC.relative_to(ROOT)}: {len(catalog['datasets'])} entries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
