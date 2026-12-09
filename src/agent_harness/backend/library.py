"""Load files into a tenant's library, which agents read at `/library/<corpus>/` and search by meaning. Library
mounts are read-only during runs; this command loads curated corpora outside them.

    python -m agent_harness.backend.library <tenant> <corpus> <file or directory>... [--manifest FILE] [--prune | --check]

Each file is kept at its path under the directory it was named in (a file named alone, at its name), with its text
indexed passage by passage (`VectorBackend`): a text file as it is, a PDF's text as `<name>.txt`
(`backend.documents`). A file with no text to read is kept, not searchable. Loading a file again replaces it. It
writes agent-protocol's store (`APS_DATABASE`), with the vector index `HARNESS_EMBED_*` describes.

Each text file's passages carry the facts the loader finds for itself: its `project` (the folder it sits in, at the top
of the corpus), its `title` (its first heading) and its `as_of` date (its last commit, else its modification time).
A `manifest.yaml` (or `.json`) in a named directory holds only the exceptions, keyed by a file's path in the library:

    /case/harness.md:
      supersedes: [/notes/harness-v0.md]      # the older file moves to the archive, `<corpus>-archive`
      summary: One line that stands in for the file when its passages are too many to show
    /internal/draft.md:
      public: false                            # not loaded at all

A superseded file is **not deleted**: it is kept in the archive library (`/library/<corpus>-archive/`), which a run
searches only when asked about history ("what changed"), so stale text stays out of the answers to current questions
and the older version stays answerable. A name in the manifest that isn't in the corpus is an error.

`--prune` also removes what the corpus no longer has (a deleted file; one now marked `public: false`), for a corpus that
is loaded whole from one place.

`--check` loads nothing and needs no database or embedding model: it says what would be loaded, to which library, in how
many passages, and exits 1 for a file with nothing to search (a CI check for the corpus).
"""

import argparse
import json
import mimetypes
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

from agent_harness.backend.documents import file_name, is_text, text_of
from agent_harness.backend.namespaces import library
from agent_harness.backend.vectors import VectorBackend


MANIFEST_NAMES = ("manifest.yaml", "manifest.yml", "manifest.json")
FIELDS = {"supersedes", "summary", "public"}
SUMMARY_CHARS = 300


def archive_of(corpus_id):
    """The library that holds a corpus's superseded files."""
    return f"{corpus_id}-archive"


def entries(paths):
    """`(path in the library, file)` for each file `paths` name, directories walked (a manifest isn't a document)."""
    for given in map(Path, paths):
        files = sorted(p for p in given.rglob("*") if p.is_file()) if given.is_dir() else [given]
        for file in files:
            if file.name in MANIFEST_NAMES:
                continue
            parts = file.relative_to(given).parts if given.is_dir() else (file.name,)
            yield "/" + "/".join(file_name(part, "file") for part in parts), file


def kind(file, data):
    mime = mimetypes.guess_type(file.name)[0]
    if mime is None:
        try:
            data.decode()
        except UnicodeDecodeError:
            return "application/octet-stream"
        return "text/plain"
    return mime


def _path(value):
    return "/" + str(value).strip("/")


def read_manifest(source):
    """`{library path: {"supersedes": [...], "summary": str, "public": bool}}` from a manifest file, or the one in a
    directory ({} without one). Anything else in an entry is an error: the manifest holds exceptions, not metadata."""
    source = Path(source)
    if source.is_dir():
        found = [source / name for name in MANIFEST_NAMES if (source / name).is_file()]
        if not found:
            return {}
        source = found[0]
    text = source.read_text(encoding="utf-8")
    if source.suffix == ".json":
        raw = json.loads(text)
    else:
        import yaml
        raw = yaml.safe_load(text)
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"{source.name}: a mapping from a file's path in the library to its exceptions")
    out = {}
    for key, entry in raw.items():
        entry = entry or {}
        extra = set(entry) - FIELDS if isinstance(entry, dict) else None
        if extra is None or extra:
            raise ValueError(f"{source.name}: {key}: only {sorted(FIELDS)} belong in the manifest, not {sorted(extra or ['a non-mapping'])}")
        supersedes = entry.get("supersedes", [])
        if not isinstance(supersedes, list) or any(not isinstance(x, str) for x in supersedes):
            raise ValueError(f"{source.name}: {key}: supersedes is a list of paths")
        summary = entry.get("summary")
        if summary is not None and (not isinstance(summary, str) or len(summary) > SUMMARY_CHARS):
            raise ValueError(f"{source.name}: {key}: summary is a string of at most {SUMMARY_CHARS} characters")
        if not isinstance(entry.get("public", True), bool):                        # not 0 or 1, which equal False and True
            raise ValueError(f"{source.name}: {key}: public is true or false")
        out[_path(key)] = {"supersedes": [_path(x) for x in supersedes], "summary": summary, "public": entry.get("public", True)}
    return out


def find_manifest(paths):
    for given in map(Path, paths):
        if given.is_dir():
            found = read_manifest(given)
            if found:
                return found
    return {}


def commit_date(file):
    """The date of the file's last commit, or None outside a repository (or when git is missing)."""
    try:
        done = subprocess.run(["git", "-C", str(file.parent), "log", "-1", "--format=%cs", "--", file.name],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() or None


def shallow(paths):
    """True when a named path is in a shallow clone of a repository: every file's last commit is then the checkout's, so
    every `as_of` is the same date, and "a newer passage outranks an older one" would mean nothing."""
    for given in map(Path, paths):
        folder = given if given.is_dir() else given.parent
        try:
            done = subprocess.run(["git", "-C", str(folder), "rev-parse", "--is-shallow-repository"],
                                  capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        if done.stdout.strip() == "true":
            return True
    return False


def facts(path, file, text, entry):
    """What a text file's passages carry: `project`, `title`, `as_of`, and the manifest's `summary` when it gave one."""
    parts = path.strip("/").split("/")
    heading = next((line.lstrip("#").strip() for line in text.splitlines() if line.startswith("#") and line.lstrip("#").strip()), None)
    out = {"project": parts[0] if len(parts) > 1 else None, "title": heading or Path(path).stem,
           "as_of": commit_date(file) or date.fromtimestamp(file.stat().st_mtime).isoformat()}
    if entry.get("summary"):
        out["summary"] = entry["summary"]
    return {k: v for k, v in out.items() if v is not None}


def _plan(paths, manifest):
    """What loading `paths` would keep: `(found, live, archived)`: the facts for each file with text, and the `(path, bytes)`
    for each file that goes to the live library and to the archive. Files the manifest marks `public: false` are left
    out. A name in the manifest that isn't in the corpus is an error."""
    given = list(entries(paths))
    known = {path for path, _ in given}
    named = set(manifest) | {ref for entry in manifest.values() for ref in entry.get("supersedes", ())}
    if named - known:
        raise ValueError(f"the manifest names files that aren't in the corpus: {sorted(named - known)}")
    superseded_by = {ref: path for path, entry in manifest.items() for ref in entry.get("supersedes", ())}
    found, live, archived = {}, [], []
    for path, file in given:
        entry = manifest.get(path, {})
        if entry.get("public", True) is False:
            continue
        data = file.read_bytes()
        mime = kind(file, data)
        text = text_of(mime, data)
        stored = path if text is None or is_text(mime) else f"{path}.txt"
        if text is not None:
            found[stored] = facts(stored, file, text, entry)
            if path in superseded_by:
                found[stored]["superseded_by"] = superseded_by[path]
        (archived if path in superseded_by else live).append((stored, data if text is None else text.encode()))
    return found, live, archived


def load(store, tenant_id, corpus_id, paths, *, passage_prefix="", manifest=None):
    """Write the files into `(tenant, "library", corpus)`; returns `{path: error, or None when kept}`. Files the manifest
    says another supersedes go to `(tenant, "library", "<corpus>-archive")` instead (and leave the live library, if an
    earlier load put them there); files it marks `public: false` are not loaded. `manifest`: the exceptions, or None
    to read the one in a named directory."""
    found, live, archived = _plan(paths, find_manifest(paths) if manifest is None else manifest)
    meta = found.get
    here = VectorBackend(store, library(tenant_id, corpus_id), passage_prefix=passage_prefix, meta=meta)
    there = VectorBackend(store, library(tenant_id, archive_of(corpus_id)), passage_prefix=passage_prefix, meta=meta)
    done = {reply.path: reply.error for reply in here.upload_files(live)} if live else {}
    done.update({reply.path: reply.error for reply in there.upload_files(archived)} if archived else {})
    for files, other in ((live, there), (archived, here)):
        for stored, _ in files:
            if done.get(stored) is None:            # a file that changed sides leaves the one it was in, once it is in the new one
                other.delete(stored)
    return done


def prune(store, tenant_id, corpus_id, paths, *, manifest=None):
    """Remove from the corpus's two libraries the files `load` of `paths` would not keep: a file deleted from the
    directory, or marked `public: false` since it was loaded. Returns the library paths removed, as
    `"<library>:<path>"`. A corpus built from several loads must not be pruned by one of them."""
    _, live, archived = _plan(paths, find_manifest(paths) if manifest is None else manifest)
    removed = []
    for corpus, files in ((corpus_id, live), (archive_of(corpus_id), archived)):
        backend = VectorBackend(store, library(tenant_id, corpus))
        held = {m["path"] for m in backend.glob("**/*", "/").matches if not m["is_dir"]}
        for path in sorted(held - {stored for stored, _ in files}):
            backend.delete(path)
            removed.append(f"{corpus}:{path}")
    return removed


def check(paths, manifest=None):
    """What `load` would do, without a store or an embedding model: `[{path, library, title, project, as_of, passages,
    problem}]` for each file, where `library` is "live" or "archive" and `problem` says why a file would not be
    searchable (no text to read, or no passages). Raises what `load` raises for a manifest it can't use."""
    from agent_harness.backend.vectors import passages
    found, live, archived = _plan(paths, find_manifest(paths) if manifest is None else manifest)
    rows = []
    for where, files in (("live", live), ("archive", archived)):
        for stored, data in files:
            facts_of = found.get(stored)
            count = len(passages(data.decode())) if facts_of is not None else 0
            problem = "no text to read" if facts_of is None else "no passages" if not count else None
            rows.append({"path": stored, "library": where, "passages": count, "problem": problem, **(facts_of or {})})
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m agent_harness.backend.library",
                                     description="Load a curated corpus into a tenant's library.")
    parser.add_argument("tenant")
    parser.add_argument("corpus")
    parser.add_argument("paths", nargs="+", help="files, and directories to load whole")
    parser.add_argument("--manifest", help="the exceptions (default: the manifest in a named directory)")
    parser.add_argument("--prune", action="store_true",
                        help="after loading, remove files from the library that are no longer in the corpus "
                             "(the named paths are then the whole corpus)")
    parser.add_argument("--check", action="store_true",
                        help="only say what would be loaded, and where (no database, no embedding model); exit 1 on a problem")
    args = parser.parse_args(argv)
    manifest = read_manifest(args.manifest) if args.manifest else None
    cut_short = shallow(args.paths)
    if cut_short:
        print("warning: the corpus is in a shallow clone, so every file's `as_of` date is the same: fetch the full history "
              "(actions/checkout fetch-depth: 0)", file=sys.stderr)
    if args.check:
        rows = check(args.paths, manifest)
        for row in rows:
            print(f"{row['path']}: {row['library']}, {row['passages']} passages, {row.get('title', '-')!r}"
                  + (f" (superseded by {row['superseded_by']})" if row.get("superseded_by") else "")
                  + (f" PROBLEM: {row['problem']}" if row["problem"] else ""))
        print(f"{len(rows)} files, {sum(r['passages'] for r in rows)} passages")
        if cut_short or any(row["problem"] for row in rows):
            raise SystemExit(1)
        return
    from agent_harness.backend.store import postgres_store
    from agent_harness.settings import HarnessSettings

    dsn = os.environ.get("APS_DATABASE")
    if not dsn:
        raise SystemExit("set APS_DATABASE: agent-protocol's Postgres, where the library is kept")
    settings = HarnessSettings.from_env()
    embeddings = settings.embeddings()
    if embeddings is None:
        raise SystemExit("set HARNESS_EMBED_URL: the embedding model the library is indexed with")
    with postgres_store(dsn, embeddings=embeddings, dims=settings.embed_dims) as store:
        kept = load(store, args.tenant, args.corpus, args.paths, passage_prefix=settings.passage_prefix, manifest=manifest)
        removed = prune(store, args.tenant, args.corpus, args.paths, manifest=manifest) if args.prune else []
    for path, error in kept.items():
        print(f"{path}: {error or 'kept'}")
    for path in removed:
        print(f"{path}: removed")
    if any(kept.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
