#!/usr/bin/env python3
"""Copy the corpora a resume-corpus image serves into evals/corpora/, each with a SOURCE.json beside it, for an eval to be
measured on what the agent server serves.

    python scripts/corpus_snapshot.py sha256:64d1fed3bfc86cfa27f20f051ac1b329193d7b328e9caad8e16b29f458cac69b
    python scripts/corpus_snapshot.py DIGEST --registry registry.local:5000 --repository personal/resume-corpus --out evals/corpora

The image is `<registry>/<repository>@<digest>` (live-resume's ingest.yml builds it; ci/promote.py commits its digest to
quantlay-infra platform/agent-harness/kustomization.yaml; the Job `resume-library` loads its /corpus as the library `resume`
and its /docs-corpus as `resume-docs`). The registry is read over HTTP (`GET /v2/...`, plain HTTP: it is the cluster's own
insecure one), the layers are applied in order, and only `corpus/` and `docs-corpus/` are kept, exactly as the image has them.
The folders are named `resume-<first 12 of the digest>` and `resume-docs-<...>`; `<name>.SOURCE.json` holds what the image and
the registry say about them (the digest, the commit of the live-resume build when a tag of the image carries it, the docs
sync's sources), the SHA-256 of every file (`files`) and its modification time in the image (`mtimes`). Nothing else goes in
the folders: the library loader loads every file it finds there.

What a study pins is the content, not the digest (`content_sha256`, printed at the end). Every sync writes the source commits into
the docs' SOURCES.json and SYNC_REPORT.*, so a docs change in any of the synced repositories gives a new image digest even when no
document the agent reads changed. Those files are `public: false` in the docs' manifest, so the loader never loads them; the content
is every file the loader is given (the manifest's `public: false` files left out), its SHA-256 and its mtime (the loader's `as_of`
for a folder outside a git checkout), per library. The same function reads it from a snapshot's SOURCE.json and from an image.
Run with PYTHONPATH=src (the manifest is read by agent_harness.backend.library's own reader).
"""

import argparse
import hashlib
import io
import json
import re
import sys
import tarfile
from pathlib import Path, PurePosixPath

import httpx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REGISTRY, REPOSITORY = "registry.local:5000", "personal/resume-corpus"
KEEP = {"corpus": ("resume", "/library/resume/"), "docs-corpus": ("resume-docs", "/library/resume-docs/")}
ACCEPT = ", ".join(("application/vnd.docker.distribution.manifest.v2+json", "application/vnd.oci.image.manifest.v1+json"))
TAG = re.compile(r"([0-9a-f]{40})-(\d+)")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def digest_of(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


class Registry:
    """The few reads of a registry's HTTP API that a snapshot needs."""

    def __init__(self, registry=REGISTRY, repository=REPOSITORY, client=None):
        self.base, self.repository = f"http://{registry}/v2/{repository}", repository
        self.client = client or httpx.Client(timeout=httpx.Timeout(300, connect=15))

    def get(self, path, **kwargs):
        reply = self.client.get(f"{self.base}/{path}", **kwargs)
        reply.raise_for_status()
        return reply

    def manifest(self, reference):
        reply = self.get(f"manifests/{reference}", headers={"Accept": ACCEPT})
        return reply.content

    def blob(self, digest):
        data = self.get(f"blobs/{digest}", follow_redirects=True).content
        if digest_of(data) != digest:
            raise ValueError(f"blob {digest} came back as {digest_of(data)}")
        return data

    def tags_of(self, digest):
        """The tags that name this manifest (the ones live-resume's build gives: `<commit>-<run>`)."""
        found = []
        for tag in self.get("tags/list").json().get("tags") or []:
            head = self.client.head(f"{self.base}/manifests/{tag}", headers={"Accept": ACCEPT})
            if head.status_code == 200 and head.headers.get("docker-content-digest") == digest:
                found.append(tag)
        return sorted(found)


def keep_path(name):
    """`name` as a path in one of the kept folders (`corpus/...`, `docs-corpus/...`), or None for anything else (and for a
    name that would leave them)."""
    parts = PurePosixPath(name.lstrip("/")).parts
    parts = tuple(p for p in parts if p != ".")
    if not parts or parts[0] not in KEEP or any(p == ".." for p in parts):
        return None
    return "/".join(parts)


def layer_entries(blob):
    """`({path: (bytes, mtime)}, {removed paths})` of the kept folders in one gzip layer: the regular files with their
    modification times (seconds), and what the layer deletes."""
    files, removed = {}, set()
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as layer:
        for member in layer:
            name = member.name
            base = PurePosixPath(name).name
            if base.startswith(".wh."):
                gone = keep_path(str(PurePosixPath(name).parent / base[4:]))
                if gone:
                    removed.add(gone)
                continue
            path = keep_path(name)
            if path is not None and member.isreg():
                files[path] = (layer.extractfile(member).read(), int(member.mtime))
    return files, removed


def layer_files(blob):
    """`({path: bytes}, {removed paths})` of the kept folders in one gzip layer: the regular files, and what the layer deletes."""
    files, removed = layer_entries(blob)
    return {p: data for p, (data, _) in files.items()}, removed


def image_entries(registry, digest):
    """`{path: (bytes, mtime)}` of `corpus/` and `docs-corpus/` as the image has them: the layers applied in order."""
    raw = registry.manifest(digest)
    if digest_of(raw) != digest:
        raise ValueError(f"the registry's manifest for {digest} hashes to {digest_of(raw)}")
    manifest = json.loads(raw)
    found = {}
    for layer in manifest["layers"]:
        files, removed = layer_entries(registry.blob(layer["digest"]))
        found = {p: d for p, d in found.items() if p not in removed and not any(p.startswith(r + "/") for r in removed)}
        found.update(files)
    return found


def image_files(registry, digest):
    """`{path: bytes}` of `corpus/` and `docs-corpus/` as the image has them: the layers applied in order."""
    return {p: data for p, (data, _) in image_entries(registry, digest).items()}


# ---- what a library is given: the content a study pins ----

def _manifest_of(files):
    """The library manifest among `{name in the folder: bytes}`, read by the loader's own `read_manifest` ({} without one)."""
    from agent_harness.backend.library import MANIFEST_NAMES, read_manifest
    import tempfile
    name = next((n for n in MANIFEST_NAMES if n in files), None)
    if name is None:
        return {}
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / name).write_bytes(files[name])
        return read_manifest(folder)


def library_content(files, mtimes, manifest):
    """`{"/<path in the folder>": [SHA-256, mtime]}` of one library folder as the loader is given it: every file but those the
    folder's manifest marks `public: false` (the loader leaves them out: the docs sync's SOURCES.json and SYNC_REPORT.*, whose
    commits and counts change with every sync), the manifest itself included. `files` is `{path: SHA-256}`, `mtimes` is
    `{path: seconds}` (the loader reads a file's mtime as its passages' `as_of` where the folder is not a git checkout, as in
    the Job), `manifest` is the folder's, as `read_manifest` gives it. A manifest's mtime is None: the loader reads its text and
    never its date, and the docs sync writes it anew (with the build's time) on every sync."""
    from agent_harness.backend.library import MANIFEST_NAMES
    hidden = {path for path, entry in manifest.items() if entry.get("public", True) is False}
    return {f"/{path}": [sha, None if path in MANIFEST_NAMES else mtimes[path]] for path, sha in sorted(files.items())
            if f"/{path}" not in hidden}


def content_sha256(content):
    """`{library: library_content}` as one hash: SHA-256 of its canonical JSON (sorted keys, no spaces)."""
    text = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def image_content(entries):
    """`{library: library_content}` of an image's kept folders, from `image_entries`."""
    content = {}
    for kept, (library, _) in KEEP.items():
        mine = {p[len(kept) + 1:]: entry for p, entry in entries.items() if p.startswith(kept + "/")}
        content[library] = library_content({p: hashlib.sha256(d).hexdigest() for p, (d, _) in mine.items()},
                                           {p: m for p, (_, m) in mine.items()}, _manifest_of({p: d for p, (d, _) in mine.items()}))
    return content


def snapshot_content(source, folder):
    """`library_content` of a snapshot folder, from its SOURCE.json (`files` and `mtimes`) and the folder's manifest. A
    ValueError for a SOURCE.json without `mtimes` (written before they were kept): snapshot the image again."""
    if not isinstance(source.get("mtimes"), dict) or set(source["mtimes"]) != set(source["files"]):
        raise ValueError(f"{source.get('name') or folder}'s SOURCE.json has no mtimes for its files: snapshot the image again")
    from agent_harness.backend.library import read_manifest
    return library_content(source["files"], source["mtimes"], read_manifest(folder))


def write_snapshot(files, out, digest, *, registry, extracted, tags=(), mtimes=None, root=ROOT):
    """Write each kept folder under `out` as `<library>-<digest12>` with its SOURCE.json; returns `{library: (folder, source)}`.
    `mtimes` (`{path: seconds}`, as `image_entries` gives them) go in SOURCE.json as `mtimes`: a checkout does not keep them."""
    short = digest.split(":", 1)[1][:12]
    commit = next((TAG.fullmatch(t).group(1) for t in tags if TAG.fullmatch(t)), None)
    written = {}
    for kept, (library, mount) in KEEP.items():
        folder = Path(out) / f"{library}-{short}"
        if folder.exists():
            raise SystemExit(f"{folder} exists: a snapshot is written once")
        mine = {p[len(kept) + 1:]: d for p, d in files.items() if p.startswith(kept + "/")}
        if not mine:
            raise SystemExit(f"the image has no files under /{kept}")
        for rel, data in sorted(mine.items()):
            target = folder / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        sources = None
        if kept == "docs-corpus" and "SOURCES.json" in mine:
            sources = json.loads(mine["SOURCES.json"].decode("utf-8"))      # the sync's record: {name: {repo, branch, commit, date, files}}
            sources = sources.get("sources", sources) if isinstance(sources, dict) else None
        image = f"{registry}@{digest}"
        source = {"name": folder.name,
                  "what": (f"The library `{library}` (mounted at {mount}) as the agent server serves it from the resume-corpus image "
                           f"{digest}: the image's /{kept} folder, copied unchanged. The Job `resume-library` loads it with --prune."),
                  "repository": "LSAL-Solutions/live-resume", "branch": "main",
                  "path": "corpus/" if kept == "corpus" else "docs-corpus/ (written by ci/sync_docs.py from the repositories in `sources`)",
                  "image": image, "tags": list(tags), "extracted": extracted, "commit": commit,
                  "commit_note": ("the commit of live-resume the image was built from, read from the registry tag of the image "
                                  "(<commit>-<run>)" if commit else "no tag of the image carries a commit"),
                  "library": library, "mount": mount,
                  **({"sources": sources} if sources else {}),
                  "note": ("The corpus is the folder beside this file, exactly as it is in the image: nothing else may go in it, "
                           "since the library loader loads every file it finds. Eval data, not library content: nothing under "
                           "evals/ is loaded into an agent's library or shipped in the platform image."),
                  "files": {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in sorted(folder.rglob("*")) if p.is_file()}}
        if mtimes is not None:
            source["mtimes"] = {rel: mtimes[f"{kept}/{rel}"] for rel in sorted(mine)}
            source["mtimes_note"] = ("each file's modification time in the image (seconds): the loader reads it as the passages' "
                                     "as_of where the folder is not a git checkout, as in the Job; a checkout of this folder does not keep it")
        source_path = Path(out) / f"{folder.name}.SOURCE.json"
        source_path.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written[library] = (folder, source_path)
    return written


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("digest", help="the image's digest, sha256:<64 hex>")
    p.add_argument("--registry", default=REGISTRY)
    p.add_argument("--repository", default=REPOSITORY)
    p.add_argument("--out", type=Path, default=ROOT / "evals" / "corpora")
    p.add_argument("--extracted", default=None, help="the date written in SOURCE.json (default: today, UTC)")
    args = p.parse_args(argv)
    if not DIGEST.fullmatch(args.digest):
        raise SystemExit(f"{args.digest!r} is not a digest: sha256:<64 hex>")
    from datetime import UTC, datetime
    registry = Registry(args.registry, args.repository)
    entries = image_entries(registry, args.digest)
    written = write_snapshot({p: d for p, (d, _) in entries.items()}, args.out, args.digest, registry=f"{args.registry}/{args.repository}",
                             tags=registry.tags_of(args.digest), mtimes={p: m for p, (_, m) in entries.items()},
                             extracted=args.extracted or datetime.now(UTC).strftime("%Y-%m-%d"))
    for library, (folder, source) in written.items():
        print(f"{library}: {sum(1 for f in folder.rglob('*') if f.is_file())} files in {folder}, {source}")
    print(f"content_sha256 {content_sha256(image_content(entries))}   (what a study spec pins: same_for_all_arms.corpus.content_sha256)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
