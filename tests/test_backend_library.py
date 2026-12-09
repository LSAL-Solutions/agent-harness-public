"""The library loader's own work (`backend/library.py`): the facts it finds for each file, the manifest's exceptions, and
superseded files going to an archive library instead of away."""

import json
import re

import pytest

pytest.importorskip("deepagents")

from langgraph.store.memory import InMemoryStore

from agent_harness.backend import VectorBackend
from agent_harness.backend.library import archive_of, check, find_manifest, load, main, prune, read_manifest, shallow
from agent_harness.backend.namespaces import library

CONCEPTS = {"pressure": 0, "sacks": 0, "edge": 0, "quarterback": 1, "budget": 2, "salary": 2, "cap": 2, "rain": 3, "snow": 3}


def embed(texts):
    out = []
    for text in texts:
        vector = [0.0] * 4 + [0.05]
        for word in re.findall(r"[a-z]+", text.lower()):
            if word in CONCEPTS:
                vector[CONCEPTS[word]] += 1.0
        out.append(vector)
    return out


def store():
    return InMemoryStore(index={"dims": 5, "embed": embed, "fields": ["text"]})


def reading(s, corpus):
    return VectorBackend(s, library("acme", corpus))


@pytest.fixture
def corpus(tmp_path):
    root = tmp_path / "corpus"
    (root / "harness").mkdir(parents=True)
    (root / "quantlay").mkdir()
    (root / "internal").mkdir()
    (root / "harness" / "case.md").write_text("# Harness case study\n\nEdge pressure produced four sacks.\n")
    (root / "harness" / "v0.md").write_text("# Harness notes, first version\n\nThe budget was the salary cap.\n")
    (root / "quantlay" / "case.md").write_text("Rain all afternoon.\n")                      # no heading
    (root / "internal" / "draft.md").write_text("# Draft\n\nThe quarterback throws.\n")
    (root / "top.md").write_text("Snow by the fourth quarter.\n")                            # not in a folder
    (root / "manifest.yaml").write_text(
        "/harness/case.md:\n  supersedes: [/harness/v0.md]\n  summary: The harness case study.\n"
        "/internal/draft.md:\n  public: false\n")
    return root


def test_each_file_is_kept_with_the_facts_the_loader_finds_and_the_manifest_gives(corpus):
    s = store()
    done = load(s, "acme", "resume", [corpus])
    assert done == {"/harness/case.md": None, "/quantlay/case.md": None, "/top.md": None, "/harness/v0.md": None}
    live = {r["path"]: r["meta"] for r in reading(s, "resume").search("pressure sacks")["results"]}
    assert live["/harness/case.md"]["project"] == "harness"
    assert live["/harness/case.md"]["title"] == "Harness case study"                           # its first heading
    assert live["/harness/case.md"]["summary"] == "The harness case study."                    # the manifest's
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", live["/harness/case.md"]["as_of"])                # not a repository: its mtime
    rain = {r["path"]: r["meta"] for r in reading(s, "resume").search("rain")["results"]}
    assert rain["/quantlay/case.md"]["title"] == "case" and "summary" not in rain["/quantlay/case.md"]
    top = {r["path"]: r["meta"] for r in reading(s, "resume").search("snow")["results"]}
    assert "project" not in top["/top.md"]                                                      # a file outside any folder


def test_a_superseded_file_goes_to_the_archive_and_stays_out_of_the_live_library(corpus):
    s = store()
    load(s, "acme", "resume", [corpus])
    live_paths = {r["path"] for r in reading(s, "resume").search("budget salary cap")["results"]}
    assert "/harness/v0.md" not in live_paths
    old = reading(s, archive_of("resume")).search("budget salary cap")["results"]
    assert [r["path"] for r in old] == ["/harness/v0.md"]
    assert old[0]["meta"]["superseded_by"] == "/harness/case.md" and old[0]["meta"]["title"] == "Harness notes, first version"
    assert reading(s, "resume").read("/harness/v0.md").error                                    # not in the live library at all


def test_a_file_marked_not_public_and_the_manifest_itself_are_not_loaded(corpus):
    s = store()
    done = load(s, "acme", "resume", [corpus])
    assert "/internal/draft.md" not in done and "/manifest.yaml" not in done
    for corpus_id in ("resume", archive_of("resume")):                                           # a search always answers: look for the path
        assert "/internal/draft.md" not in {r["path"] for r in reading(s, corpus_id).search("quarterback")["results"]}
        assert reading(s, corpus_id).read("/internal/draft.md").error


def test_a_file_that_changes_sides_leaves_the_library_it_was_in(corpus):
    s = store()
    load(s, "acme", "resume", [corpus])
    (corpus / "manifest.yaml").write_text("/harness/case.md:\n  summary: Still the case study.\n")      # v0 no longer superseded
    load(s, "acme", "resume", [corpus])
    assert "/harness/v0.md" in {r["path"] for r in reading(s, "resume").search("budget salary cap")["results"]}
    assert reading(s, archive_of("resume")).read("/harness/v0.md").error                                 # gone from the archive
    (corpus / "manifest.yaml").write_text("/harness/case.md:\n  supersedes: [/harness/v0.md]\n")           # and back again
    load(s, "acme", "resume", [corpus])
    assert not any(r["path"] == "/harness/v0.md" for r in reading(s, "resume").search("budget salary cap")["results"])
    assert [r["path"] for r in reading(s, archive_of("resume")).search("budget salary cap")["results"]] == ["/harness/v0.md"]


def test_a_file_stays_in_the_library_it_was_in_until_it_is_in_the_new_one(corpus):
    down = {"on": False}

    def flaky(texts):
        if down["on"] and any("sacks" in text for text in texts):
            raise ConnectionError("the embedding model is down")
        return embed(texts)

    s = InMemoryStore(index={"dims": 5, "embed": flaky, "fields": ["text"]})
    load(s, "acme", "resume", [corpus])
    assert not reading(s, "resume").read("/harness/case.md").error                                       # live
    down["on"] = True
    (corpus / "manifest.yaml").write_text("/harness/v0.md:\n  supersedes: [/harness/case.md]\n")          # case.md is archived now
    done = load(s, "acme", "resume", [corpus])
    assert done["/harness/case.md"] and done["/harness/v0.md"] is None                                   # its archive write failed; v0's did not
    assert not reading(s, "resume").read("/harness/case.md").error                                       # still live: in a library, not neither
    assert reading(s, archive_of("resume")).read("/harness/case.md").error
    assert not reading(s, "resume").read("/harness/v0.md").error and reading(s, archive_of("resume")).read("/harness/v0.md").error
    down["on"] = False
    assert all(error is None for error in load(s, "acme", "resume", [corpus]).values())                  # a rerun finishes the move
    assert reading(s, "resume").read("/harness/case.md").error and not reading(s, archive_of("resume")).read("/harness/case.md").error


def test_a_corpus_in_a_shallow_clone_fails_the_check_because_every_date_would_be_the_same(corpus, tmp_path, capsys):
    import shutil
    import subprocess
    if shutil.which("git") is None:
        pytest.skip("git is not installed")

    def git(*args, cwd):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)

    origin = tmp_path / "origin"
    shutil.copytree(corpus, origin / "corpus")
    git("init", "-q", cwd=origin)
    git("add", "-A", cwd=origin)
    git("commit", "-q", "-m", "one", cwd=origin)
    (origin / "corpus" / "top.md").write_text("Snow by the fourth quarter, again.\n")
    git("commit", "-q", "-am", "two", cwd=origin)
    git("clone", "-q", "--depth", "1", f"file://{origin}", "shallow", cwd=tmp_path)
    assert shallow([origin / "corpus"]) is False and shallow([tmp_path / "shallow" / "corpus"]) is True
    assert shallow([tmp_path / "nowhere"]) is False
    main(["acme", "resume", str(origin / "corpus"), "--check"])                                          # a full clone is fine
    with pytest.raises(SystemExit) as stopped:
        main(["acme", "resume", str(tmp_path / "shallow" / "corpus"), "--check"])
    assert stopped.value.code == 1 and "shallow clone" in capsys.readouterr().err


def test_loading_again_replaces_files_and_changes_nothing_else(corpus):
    s = store()
    load(s, "acme", "resume", [corpus])
    (corpus / "harness" / "case.md").write_text("# Harness case study\n\nEdge pressure, six sacks now.\n")
    assert load(s, "acme", "resume", [corpus])["/harness/case.md"] is None
    hits = [r["text"] for r in reading(s, "resume").search("pressure sacks")["results"] if r["path"] == "/harness/case.md"]
    assert len(hits) == 1 and "six sacks" in hits[0] and "four sacks" not in hits[0]


def test_a_manifest_that_names_a_file_that_is_not_there_is_refused(corpus):
    (corpus / "manifest.yaml").write_text("/harness/case.md:\n  supersedes: [/harness/nope.md]\n")
    with pytest.raises(ValueError, match=r"aren't in the corpus: \['/harness/nope.md'\]"):
        load(store(), "acme", "resume", [corpus])


def test_the_manifest_holds_exceptions_only(tmp_path):
    for body, message in (("/a.md:\n  title: Mine\n", "only"), ("/a.md:\n  supersedes: /b.md\n", "list of paths"),
                          ("/a.md:\n  public: maybe\n", "true or false"), ("/a.md:\n  public: 0\n", "true or false"), ("/a.md:\n  public: 1\n", "true or false"), ("/a.md:\n  summary: " + "x" * 400 + "\n", "at most 300")):
        (tmp_path / "manifest.yaml").write_text(body)
        with pytest.raises(ValueError, match=message):
            read_manifest(tmp_path)
    (tmp_path / "manifest.yaml").write_text("")
    assert read_manifest(tmp_path) == {}
    (tmp_path / "manifest.yaml").unlink()
    (tmp_path / "manifest.json").write_text(json.dumps({"a.md": {"supersedes": ["b.md"]}}))                 # json, paths without a slash
    assert read_manifest(tmp_path) == {"/a.md": {"supersedes": ["/b.md"], "summary": None, "public": True}}
    assert find_manifest([tmp_path]) == read_manifest(tmp_path) and find_manifest([tmp_path / "nowhere"]) == {}


def test_check_says_what_would_be_loaded_without_a_store(corpus, capsys):
    rows = {row["path"]: row for row in check([corpus])}
    assert set(rows) == {"/harness/case.md", "/harness/v0.md", "/quantlay/case.md", "/top.md"}       # not the draft, not the manifest
    assert rows["/harness/case.md"]["library"] == "live" and rows["/harness/case.md"]["title"] == "Harness case study"
    assert rows["/harness/v0.md"]["library"] == "archive" and rows["/harness/v0.md"]["superseded_by"] == "/harness/case.md"
    assert all(row["passages"] >= 1 and row["problem"] is None for row in rows.values())
    main(["acme", "resume", str(corpus), "--check"])                                                  # no database, no embedding model
    out = capsys.readouterr().out
    assert "/harness/v0.md: archive" in out and "(superseded by /harness/case.md)" in out and out.rstrip().endswith("4 files, 4 passages")


def test_check_fails_for_a_file_with_nothing_to_search(corpus, capsys):
    (corpus / "blank.md").write_text("\n  \n")
    assert {r["path"]: r["problem"] for r in check([corpus])}["/blank.md"] == "no passages"
    with pytest.raises(SystemExit) as raised:
        main(["acme", "resume", str(corpus), "--check"])
    assert raised.value.code == 1 and "PROBLEM: no passages" in capsys.readouterr().out
    (corpus / "manifest.yaml").write_text("/harness/case.md:\n  supersedes: [/harness/nope.md]\n")
    with pytest.raises(ValueError, match="aren't in the corpus"):
        check([corpus])


def test_prune_removes_what_the_corpus_no_longer_has_and_nothing_else(corpus):
    s = store()
    load(s, "acme", "resume", [corpus])
    load(s, "acme", "other", [corpus])                                                              # another corpus, untouched
    (corpus / "top.md").unlink()                                                                    # deleted
    (corpus / "manifest.yaml").write_text("/harness/case.md:\n  supersedes: [/harness/v0.md]\n/quantlay/case.md:\n  public: false\n")
    assert prune(s, "acme", "resume", [corpus]) == ["resume:/quantlay/case.md", "resume:/top.md"]
    live = {r["path"] for r in reading(s, "resume").search("pressure sacks rain snow")["results"]}
    assert live == {"/harness/case.md"}
    assert reading(s, "resume").read("/top.md").error and reading(s, "resume").read("/quantlay/case.md").error
    assert [r["path"] for r in reading(s, archive_of("resume")).search("budget")["results"]] == ["/harness/v0.md"]   # the archive kept
    assert not reading(s, "other").read("/top.md").error                                            # the other corpus kept its copy
    assert prune(s, "acme", "resume", [corpus]) == []                                               # and a second prune finds nothing


@pytest.fixture
def utc(monkeypatch):
    import time
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def docs(tmp_path, utc):
    """What live-resume's `ci/sync_docs.py` writes for the corpus `resume-docs`: the documents at `<project>/<path>`, each
    dated by its modification time (there is no git history), and the sync's own report files, which its manifest hides."""
    import os
    from datetime import datetime, timezone
    root = tmp_path / "docs-corpus"
    written = {"quantlay/README.md": ("# Quantlay\n\nThe quarterback view reads the weather feed: rain and snow delays.\n", (2026, 11, 8)),
               "quantlay/docs/backend/session.md": ("# Session service\n\nThe session budget is the salary cap of a run.\n", (2026, 10, 2)),
               "harness/docs/BACKEND.md": ("# Backend\n\nEdge pressure on the store produced four sacks of load.\n", (2026, 10, 27))}
    for name, (text, day) in written.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        stamp = datetime(*day, 12, tzinfo=timezone.utc).timestamp()
        os.utime(file, (stamp, stamp))
    (root / "SOURCES.json").write_text('{"quantlay": {"repo": "LSAL-Solutions/quantlay", "commit": "abc"}}\n')
    (root / "SYNC_REPORT.json").write_text('{"totals": {"kept": 3}}\n')
    (root / "SYNC_REPORT.md").write_text("## Docs synced for Ask\n\n3 documents kept.\n")
    (root / "manifest.yaml").write_text('"/SOURCES.json":\n  public: false\n"/SYNC_REPORT.json":\n  public: false\n"/SYNC_REPORT.md":\n  public: false\n')
    return root


def test_a_generated_docs_directory_is_a_second_corpus_with_its_own_project_title_and_date(docs):
    rows = {row["path"]: row for row in check([docs])}
    assert set(rows) == {"/quantlay/README.md", "/quantlay/docs/backend/session.md", "/harness/docs/BACKEND.md"}      # not the sync's report files
    assert {row["library"] for row in rows.values()} == {"live"}                                                      # no archive: nothing supersedes
    assert rows["/quantlay/README.md"]["project"] == "quantlay" and rows["/harness/docs/BACKEND.md"]["project"] == "harness"
    assert rows["/quantlay/docs/backend/session.md"]["title"] == "Session service"
    assert [rows[p]["as_of"] for p in ("/quantlay/README.md", "/quantlay/docs/backend/session.md", "/harness/docs/BACKEND.md")] == [
        "2026-11-08", "2026-10-02", "2026-10-27"]                                                                      # the source commit's date
    s = store()
    done = load(s, "acme", "resume-docs", [docs])
    assert done == {"/quantlay/README.md": None, "/quantlay/docs/backend/session.md": None, "/harness/docs/BACKEND.md": None}
    hit = reading(s, "resume-docs").search("rain and snow weather")["results"][0]
    assert hit["path"] == "/quantlay/README.md" and hit["meta"]["project"] == "quantlay" and hit["meta"]["as_of"] == "2026-11-08"
    assert reading(s, "resume-docs").read("/SOURCES.json").error and reading(s, "resume-docs").read("/SYNC_REPORT.md").error


def test_the_docs_corpus_is_checked_loaded_and_pruned_apart_from_the_notes(corpus, docs, capsys):
    s = store()
    load(s, "acme", "resume", [corpus])
    load(s, "acme", "resume-docs", [docs])
    assert not {r["path"] for r in reading(s, "resume").search("rain snow weather quarterback")["results"]} & {"/quantlay/README.md"}
    assert not {r["path"] for r in reading(s, "resume-docs").search("pressure sacks rain snow")["results"]} & {"/harness/case.md", "/top.md"}
    (docs / "quantlay" / "docs" / "backend" / "session.md").unlink()                                                    # gone from the source repository
    assert prune(s, "acme", "resume-docs", [docs]) == ["resume-docs:/quantlay/docs/backend/session.md"]               # and only that, from only that corpus
    assert reading(s, "resume-docs").read("/quantlay/docs/backend/session.md").error
    assert not reading(s, "resume-docs").read("/quantlay/README.md").error and not reading(s, "resume").read("/harness/case.md").error
    assert [r["path"] for r in reading(s, archive_of("resume")).search("budget")["results"]] == ["/harness/v0.md"]      # the notes' archive is untouched
    assert prune(s, "acme", "resume", [corpus]) == []                                                                   # the notes were not pruned by the docs' load
    main(["acme", "resume-docs", str(docs), "--check"])
    out = capsys.readouterr().out
    assert "/harness/docs/BACKEND.md: live, 1 passages, 'Backend'" in out and "SOURCES.json" not in out and out.rstrip().endswith("2 files, 2 passages")


def test_a_docs_directory_whose_report_files_are_missing_is_refused_by_its_own_manifest(docs):
    (docs / "SYNC_REPORT.json").unlink()
    with pytest.raises(ValueError, match=r"aren't in the corpus: \['/SYNC_REPORT.json'\]"):
        check([docs])
