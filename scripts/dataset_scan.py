#!/usr/bin/env python3
"""A read-only, low-impact census of dataset directories: what evals/catalog/datasets.json was made from. Standard library
(parquet footers need pyarrow when it is installed: the nodes' system python3 has it).

    python3 scripts/dataset_scan.py census DEPTH ROOT [ROOT ...]     # sizes, file counts, newest mtime per directory
    python3 scripts/dataset_scan.py peek [--per N] DIR_OR_FILE ...   # field names of a few sample files per type

Run on another node by feeding the script to its python: `ssh spark1 'ionice -c3 nice -n19 python3 - census 2 ~/hf-cache' < scripts/dataset_scan.py`
(no argument needs a path on this host). Both print one JSON document. The nodes share unified memory with running models, so:
the process lowers its own priority, `census` only lists directories and stats files (it opens nothing), and `peek` reads
at most a jsonl's first line (and counts lines of files up to 150 MB), a json up to 5 MB, a csv header, a parquet footer,
a zip's member list and a sqlite file's table names (opened read-only and immutable). It never descends into a directory named
`protected`, `.git`, `node_modules`, `__pycache__`, `.venv` or `site-packages`, and never follows symlinks.
"""

import json
import os
import re
import sqlite3
import sys
import zipfile

PRUNE = {".git", "node_modules", "__pycache__", ".venv", "venv", "site-packages", ".mypy_cache", ".pytest_cache", ".ruff_cache",
         ".tox", ".next", ".dart_tool", ".gradle", "Pods", ".terraform", "protected"}
ENTRY_LIMIT = int(os.environ.get("SCAN_LIMIT", "400000"))       # directory entries looked at per root
SAMPLE_LIMIT = 20000                                             # directory entries a peek looks at per root
TYPES = {".parquet": "parquet", ".jsonl": "jsonl", ".json": "json", ".csv": "csv", ".tsv": "csv", ".npz": "npz", ".sqlite3": "sqlite",
         ".sqlite": "sqlite", ".db": "sqlite", ".md": "md", ".arrow": "arrow", ".npy": "npy", ".pt": "pt", ".duckdb": "duckdb",
         ".yaml": "yaml", ".yml": "yaml", ".pdf": "pdf", ".htm": "html", ".html": "html", ".txt": "txt"}
NOT_OPENED = {"pt", "npy", "pdf", "html", "duckdb", "txt", "yaml", "arrow"}


def census(roots, depth):
    """`[{root, truncated, entries, dirs: {relative dir: {files, bytes, exts, newest, oldest}}}]` for directories down to `depth`."""
    out = []
    for root in roots:
        root = os.path.expanduser(root)
        if not os.path.exists(root):
            out.append({"root": root, "missing": True})
            continue
        if os.path.isfile(root):
            st = os.stat(root)
            ext = os.path.splitext(root)[1].lower() or "(none)"
            out.append({"root": root, "truncated": False, "entries": 1, "dirs": {".": {"files": 1, "bytes": st.st_size, "exts": {ext: [1, st.st_size]},
                                                                                      "newest": st.st_mtime, "oldest": st.st_mtime}}})
            continue
        per_dir, seen, stack = {}, 0, [root]
        while stack and seen <= ENTRY_LIMIT:
            path = stack.pop()
            try:
                entries = list(os.scandir(path))
            except OSError:
                continue
            own = {"files": 0, "bytes": 0, "exts": {}, "newest": 0, "oldest": 1e18}
            for e in entries:
                seen += 1
                try:
                    if e.is_symlink():
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if e.name not in PRUNE:
                            stack.append(e.path)
                        continue
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                ext = os.path.splitext(e.name)[1].lower() or "(none)"
                own["files"] += 1
                own["bytes"] += st.st_size
                slot = own["exts"].setdefault(ext, [0, 0])
                slot[0] += 1
                slot[1] += st.st_size
                own["newest"], own["oldest"] = max(own["newest"], st.st_mtime), min(own["oldest"], st.st_mtime)
            per_dir[path] = own
        rolled = {}
        for path, own in per_dir.items():
            parts = [] if path == root else os.path.relpath(path, root).split(os.sep)
            for k in range(min(len(parts), depth) + 1):
                key = os.sep.join(parts[:k]) or "."
                r = rolled.setdefault(key, {"files": 0, "bytes": 0, "exts": {}, "newest": 0, "oldest": 1e18})
                r["files"] += own["files"]
                r["bytes"] += own["bytes"]
                r["newest"], r["oldest"] = max(r["newest"], own["newest"]), min(r["oldest"], own["oldest"])
                for ext, (n, b) in own["exts"].items():
                    slot = r["exts"].setdefault(ext, [0, 0])
                    slot[0] += n
                    slot[1] += b
        for r in rolled.values():
            r["exts"] = dict(sorted(r["exts"].items(), key=lambda kv: -kv[1][1])[:8])
            r["oldest"] = 0 if r["oldest"] == 1e18 else r["oldest"]
        out.append({"root": root, "truncated": seen > ENTRY_LIMIT, "entries": seen, "dirs": rolled})
    return out


def _keys(value):
    if isinstance(value, dict):
        return list(value)[:30]
    if isinstance(value, list):
        return {"list_len": len(value), "item": _keys(value[0]) if value else None}
    return type(value).__name__


def peek_file(path, kind, size):
    """Field names (and a row count where it is cheap) of one file."""
    out = {"file": path, "bytes": size, "type": kind}
    try:
        if kind == "parquet":
            import pyarrow.parquet as pq
            f = pq.ParquetFile(path)
            out.update(rows=f.metadata.num_rows, fields=f.schema_arrow.names[:40], nfields=len(f.schema_arrow.names))
        elif kind == "jsonl":
            with open(path, "rb") as fh:
                first = fh.readline(2_000_000)
            try:
                out["fields"] = _keys(json.loads(first))
            except ValueError:
                out["fields"] = "unparseable first line"
            if size <= 150_000_000:
                with open(path, "rb") as fh:
                    out["rows"] = sum(chunk.count(b"\n") for chunk in iter(lambda: fh.read(1 << 20), b""))
        elif kind == "json":
            if size <= 5_000_000:
                with open(path, "rb") as fh:
                    out["fields"] = _keys(json.load(fh))
            else:
                with open(path, "rb") as fh:
                    head = fh.read(4096).decode("utf-8", "replace")
                out["fields"] = list(dict.fromkeys(re.findall(r'"([A-Za-z0-9_.\- ]{1,40})"\s*:', head)))[:20]
                out["note"] = "keys from the first 4 KB"
        elif kind == "csv":
            with open(path, "r", errors="replace") as fh:
                out["fields"] = fh.readline(20000).strip().split(",")[:40]
        elif kind == "npz":
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
            out.update(members=len(names), fields=names[:20])
        elif kind == "sqlite":
            con = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
            out["fields"] = [r[0] for r in con.execute("select name from sqlite_master where type='table' limit 40")]
            con.close()
        elif kind == "md":
            with open(path, "r", errors="replace") as fh:
                out["fields"] = next((line.strip()[:120] for line in fh if line.strip()), None)
    except Exception as error:  # noqa: BLE001 - a file that will not open is a finding, not a failure
        out["error"] = f"{type(error).__name__}: {str(error)[:100]}"
    return out


def peek(roots, per=2):
    results = []
    for root in roots:
        root = os.path.expanduser(root)
        start = len(results)
        if os.path.isfile(root):
            kind = TYPES.get(os.path.splitext(root)[1].lower(), "other")
            results.append(peek_file(root, kind, os.path.getsize(root)) if kind not in NOT_OPENED else {"file": root, "type": kind})
        else:
            picked, seen, stack = {}, 0, [root]
            while stack and seen < SAMPLE_LIMIT:
                directory = stack.pop()
                try:
                    entries = sorted(os.scandir(directory), key=lambda e: e.name)
                except OSError:
                    continue
                for e in entries:
                    seen += 1
                    try:
                        if e.is_symlink():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if e.name not in PRUNE:
                                stack.append(e.path)
                            continue
                        kind = TYPES.get(os.path.splitext(e.name)[1].lower())
                        if kind and len(picked.setdefault(kind, [])) < per:
                            picked[kind].append((e.path, e.stat().st_size))
                    except OSError:
                        continue
            for kind, files in picked.items():
                results += [({"file": p, "bytes": s, "type": kind} if kind in NOT_OPENED else peek_file(p, kind, s)) for p, s in files]
        for r in results[start:]:
            r["root"] = root
    return results


def main(argv):
    os.nice(19)
    if len(argv) < 2 or argv[0] not in ("census", "peek"):
        print(__doc__, file=sys.stderr)
        return 2
    if argv[0] == "census":
        print(json.dumps(census(argv[2:], int(argv[1]))))
    else:
        rest, per = argv[1:], 2
        if rest and rest[0] == "--per":
            per, rest = int(rest[1]), rest[2:]
        print(json.dumps(peek(rest, per)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
