"""scripts/corpus_snapshot.py against a fake registry (httpx.MockTransport): the layers applied in order, only /corpus and
/docs-corpus kept, the files hashed into SOURCE.json with their mtimes, a snapshot written once, and the content a study pins
read alike from an image and from its snapshot. No network."""

import gzip
import hashlib
import io
import json
import tarfile

import httpx
import pytest

from evals_support import load

snap = load("scripts/corpus_snapshot.py", "corpus_snapshot_under_test")


BASE, TOP = 1791806400, 1796731200                     # the two layers' files' mtimes (noon of a commit day, as the docs sync writes them)


MANIFEST = '"/SOURCES.json":\n  public: false\n'        # as the docs sync writes it: the sync's record is not a document


def layer(files, whiteouts=(), mtime=0, mtimes=None):
    """A gzip layer holding `files` ({path: text}) with `mtime` (or `mtimes[path]`), a symlink and a directory, and the
    whiteouts of `whiteouts`."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        directory = tarfile.TarInfo("corpus")
        directory.type = tarfile.DIRTYPE
        tar.addfile(directory)
        for path, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(path)
            info.size, info.mtime = len(data), (mtimes or {}).get(path, mtime)
            tar.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("corpus/link.md")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
        for path in whiteouts:
            info = tarfile.TarInfo(path.rsplit("/", 1)[0] + "/.wh." + path.rsplit("/", 1)[1])
            tar.addfile(info)
    return gzip.compress(out.getvalue())


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


class Registry:
    """`GET /v2/<repo>/manifests|blobs|tags`: one image of two layers (the second changes a note and removes one) and tags."""

    def __init__(self, commit="abc", x_mtime=BASE):
        """`commit`: the one the docs sync writes into SOURCES.json; `x_mtime`: docs-corpus/d/x.md's mtime."""
        sources = json.dumps({"harness": {"repo": "LSAL-Solutions/agent-harness", "commit": commit, "files": 1}})
        self.base = layer({"corpus/a.md": "# A\nfirst\n", "corpus/old.md": "# Old\n", "docs-corpus/d/x.md": "# X\n", "etc/shadow": "no",
                           "../escape.md": "no", "corpus/../../out.md": "no", "docs-corpus/manifest.yaml": MANIFEST,
                           "docs-corpus/SOURCES.json": sources}, mtime=BASE, mtimes={"docs-corpus/d/x.md": x_mtime})
        self.top = layer({"corpus/a.md": "# A\nsecond\n", "corpus/b.md": "# B\n"}, whiteouts=["corpus/old.md"], mtime=TOP)
        self.blobs = {sha(self.base): self.base, sha(self.top): self.top}
        config = json.dumps({"architecture": "arm64"}).encode()
        self.blobs[sha(config)] = config
        self.manifest = json.dumps({"schemaVersion": 2, "mediaType": "application/vnd.docker.distribution.manifest.v2+json",
                                    "config": {"digest": sha(config)}, "layers": [{"digest": sha(self.base)}, {"digest": sha(self.top)}]}).encode()
        self.digest = sha(self.manifest)
        self.tags = {f"{'a' * 40}-123": self.digest, "latest": self.digest, "other": sha(b"another")}
        self.requests = []

    def handler(self, request):
        self.requests.append(request)
        path = request.url.path
        if path.endswith("/tags/list"):
            return httpx.Response(200, json={"name": "personal/resume-corpus", "tags": list(self.tags)})
        reference = path.rsplit("/", 1)[1]
        if "/manifests/" in path:
            digest = self.tags.get(reference, reference)
            if digest != self.digest:
                return httpx.Response(404)
            return httpx.Response(200, content=self.manifest, headers={"docker-content-digest": self.digest})
        if "/blobs/" in path and reference in self.blobs:
            return httpx.Response(200, content=self.blobs[reference])
        return httpx.Response(404)

    def client(self):
        return snap.Registry(client=httpx.Client(transport=httpx.MockTransport(self.handler)))


def test_the_layers_are_applied_in_order_and_only_the_two_corpus_folders_are_kept():
    registry = Registry()
    files = snap.image_files(registry.client(), registry.digest)
    assert sorted(files) == ["corpus/a.md", "corpus/b.md", "docs-corpus/SOURCES.json", "docs-corpus/d/x.md", "docs-corpus/manifest.yaml"]
    assert files["corpus/a.md"] == b"# A\nsecond\n"                       # the later layer wins; old.md was removed; no symlink, no etc/, no escape


def test_a_snapshot_is_written_with_its_source_file_hashes_the_image_and_the_commit_of_its_tag(tmp_path):
    registry = Registry()
    client = registry.client()
    files = snap.image_files(client, registry.digest)
    tags = client.tags_of(registry.digest)
    assert tags == [f"{'a' * 40}-123", "latest"]
    written = snap.write_snapshot(files, tmp_path, registry.digest, registry="registry.local:5000/personal/resume-corpus", tags=tags,
                                  extracted="2026-12-08")
    short = registry.digest.split(":")[1][:12]
    folder, source_path = written["resume"]
    assert folder == tmp_path / f"resume-{short}" and sorted(p.name for p in folder.iterdir()) == ["a.md", "b.md"]
    source = json.loads(source_path.read_text())
    assert source["image"] == f"registry.local:5000/personal/resume-corpus@{registry.digest}" and source["commit"] == "a" * 40
    assert source["library"] == "resume" and source["mount"] == "/library/resume/" and source["extracted"] == "2026-12-08"
    assert source["files"] == {"a.md": hashlib.sha256(b"# A\nsecond\n").hexdigest(), "b.md": hashlib.sha256(b"# B\n").hexdigest()}
    docs, docs_source = written["resume-docs"]
    assert docs.name == f"resume-docs-{short}" and (docs / "d" / "x.md").read_text() == "# X\n"
    assert json.loads(docs_source.read_text())["sources"] == {"harness": {"repo": "LSAL-Solutions/agent-harness", "commit": "abc", "files": 1}}
    assert set(json.loads(docs_source.read_text())["files"]) == {"SOURCES.json", "d/x.md", "manifest.yaml"}
    with pytest.raises(SystemExit, match="a snapshot is written once"):
        snap.write_snapshot(files, tmp_path, registry.digest, registry="r", extracted="2026-12-08")


def test_a_manifest_or_blob_that_is_not_what_its_digest_says_is_refused(tmp_path):
    registry = Registry()
    registry.manifest = registry.manifest + b" "                                # the registry gives other bytes than the digest names
    with pytest.raises(ValueError, match="hashes to"):
        snap.image_files(registry.client(), registry.digest)
    registry = Registry()
    first = next(iter(registry.blobs))
    registry.blobs[first] = b"tampered"
    with pytest.raises(ValueError, match="came back as"):
        snap.image_files(registry.client(), registry.digest)


def test_the_command_takes_a_digest_and_nothing_else(tmp_path):
    with pytest.raises(SystemExit, match="is not a digest"):
        snap.main(["latest", "--out", str(tmp_path)])
    with pytest.raises(SystemExit, match="no files under /corpus"):
        snap.write_snapshot({"docs-corpus/x.md": b"x"}, tmp_path, "sha256:" + "a" * 64, registry="r", extracted="2026-12-08")
    assert snap.keep_path("/corpus/a.md") == "corpus/a.md" and snap.keep_path("./docs-corpus/x/../y") is None and snap.keep_path("etc/x") is None


def test_the_snapshot_keeps_each_files_mtime_in_the_image(tmp_path):
    registry = Registry()
    entries = snap.image_entries(registry.client(), registry.digest)
    assert entries["corpus/a.md"] == (b"# A\nsecond\n", TOP) and entries["docs-corpus/d/x.md"] == (b"# X\n", BASE)
    files, mtimes = {p: d for p, (d, _) in entries.items()}, {p: m for p, (_, m) in entries.items()}
    written = snap.write_snapshot(files, tmp_path, registry.digest, registry="r", extracted="2026-12-08", mtimes=mtimes)
    assert json.loads(written["resume"][1].read_text())["mtimes"] == {"a.md": TOP, "b.md": TOP}
    assert json.loads(written["resume-docs"][1].read_text())["mtimes"] == {"SOURCES.json": BASE, "d/x.md": BASE, "manifest.yaml": BASE}


def test_the_content_is_what_the_loader_is_given_read_alike_from_the_image_and_from_its_snapshot(tmp_path):
    registry = Registry()
    entries = snap.image_entries(registry.client(), registry.digest)
    content = snap.image_content(entries)
    h = lambda text: hashlib.sha256(text.encode()).hexdigest()                                       # noqa: E731
    assert content == {"resume": {"/a.md": [h("# A\nsecond\n"), TOP], "/b.md": [h("# B\n"), TOP]},
                       "resume-docs": {"/d/x.md": [h("# X\n"), BASE], "/manifest.yaml": [h(MANIFEST), None]}}   # no SOURCES.json: public: false
    written = snap.write_snapshot({p: d for p, (d, _) in entries.items()}, tmp_path, registry.digest, registry="r", extracted="2026-12-08",
                                  mtimes={p: m for p, (_, m) in entries.items()})
    from_snapshot = {library: snap.snapshot_content(json.loads(source.read_text()), folder) for library, (folder, source) in written.items()}
    assert from_snapshot == content and snap.content_sha256(from_snapshot) == snap.content_sha256(content)


def test_a_resync_that_changes_only_the_syncs_record_keeps_the_content_and_a_changed_date_does_not():
    first = Registry()
    resynced = Registry(commit="def")                                   # a new digest: SOURCES.json names another commit
    redated = Registry(x_mtime=TOP)                                     # a document's as_of moved
    content = {r.digest: snap.content_sha256(snap.image_content(snap.image_entries(r.client(), r.digest))) for r in (first, resynced, redated)}
    assert first.digest != resynced.digest and content[first.digest] == content[resynced.digest]
    assert content[first.digest] != content[redated.digest]


def test_a_snapshot_without_mtimes_has_no_content_to_pin(tmp_path):
    with pytest.raises(ValueError, match="no mtimes for its files: snapshot the image again"):
        snap.snapshot_content({"name": "resume-x", "files": {"a.md": "00"}}, tmp_path)
    with pytest.raises(ValueError, match="no mtimes"):
        snap.snapshot_content({"name": "resume-x", "files": {"a.md": "00"}, "mtimes": {}}, tmp_path)
