"""`backend.export`: a person takes the general team's skill evaluations out of the store as a tar.gz."""

import io
import tarfile

import pytest

pytest.importorskip("deepagents")

from deepagents.backends import StoreBackend
from langgraph.store.memory import InMemoryStore

from agent_harness.backend.export import archive, files


def test_a_knowledge_base_prefix_comes_out_as_a_tar_with_every_file():
    store = InMemoryStore()
    kept = StoreBackend(store=store, namespace=lambda _runtime: ("estate-internal", "knowledge", "general", "files"))
    notes = [(f"/skill-evals/lib{i % 7}/skill-{i}.md", f"note {i}".encode()) for i in range(600)]
    kept.upload_files([*notes, ("/skill-evals/marketing/dataset.json", b"[]"), ("/sources/hooks.md", b"elsewhere")])
    found = list(files(store, "estate-internal", "knowledge", "general", "/skill-evals/"))
    assert len(found) == 601 and ("/skill-evals/marketing/dataset.json", b"[]") in found
    assert all(path.startswith("/skill-evals/") for path, _ in found)
    out = io.BytesIO()
    archive(found, out)
    out.seek(0)
    with tarfile.open(fileobj=out, mode="r:gz") as tar:
        assert tar.extractfile("skill-evals/lib3/skill-3.md").read() == b"note 3"
        assert len(tar.getnames()) == 601
    assert list(files(store, "other-tenant", "knowledge", "general", "/skill-evals/")) == []
    memory = StoreBackend(store=store, namespace=lambda _runtime: ("estate-internal", "team", "general"))
    memory.upload_files([("/skill-evals/INDEX.md", b"| Library | Skill |")])
    assert list(files(store, "estate-internal", "team", "general", "/skill-evals/")) == [
        ("/skill-evals/INDEX.md", b"| Library | Skill |")]
    with pytest.raises(ValueError):
        list(files(store, "estate-internal", "agent", "general"))
