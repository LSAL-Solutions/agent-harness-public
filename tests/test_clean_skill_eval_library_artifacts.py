import pytest

pytest.importorskip("deepagents")

from deepagents.backends import StoreBackend
from langgraph.store.memory import InMemoryStore

from scripts.clean_skill_eval_library_artifacts import clean


def library_files(store, tenant, library):
    namespace = (tenant, "library", library, "files")
    return StoreBackend(store=store, namespace=lambda _runtime: namespace)


def test_cleanup_removes_only_evaluation_artifacts_from_estate_internal_libraries():
    store = InMemoryStore()
    library_files(store, "estate-internal", "design").upload_files([
        ("/dataset.json", b"[]"),
        ("/evaluators/README.md", b"Evaluator notes"),
        ("/evaluators/judge_prompt.txt", b"Judge instructions"),
        ("/frontend_design_evaluator.py", b"Unrelated library content"),
        ("/notes/dataset.json", b"Nested data is unrelated"),
    ])
    library_files(store, "estate-internal", "authoring").upload_files([
        ("/evaluators/evaluator.py", b"Evaluator"),
        ("/SKILL.md", b"Unrelated library content"),
    ])
    library_files(store, "other-tenant", "design").upload_files([
        ("/dataset.json", b"[]"), ("/evaluators/judge_prompt.txt", b"Keep this")
    ])
    store.put(("estate-internal", "library", "design", "passages"), "/dataset.json#0",
              {"path": "/dataset.json", "text": "expected output"})
    store.put(("estate-internal", "library", "design", "passages"), "/frontend_design_evaluator.py#0",
              {"path": "/frontend_design_evaluator.py", "text": "library text"})

    assert clean(store) == 4

    assert store.get(("estate-internal", "library", "design", "files"), "/dataset.json") is None
    assert store.get(("estate-internal", "library", "design", "files"), "/evaluators/README.md") is None
    assert store.get(("estate-internal", "library", "design", "files"), "/evaluators/judge_prompt.txt") is None
    assert store.get(("estate-internal", "library", "design", "files"), "/frontend_design_evaluator.py")
    assert store.get(("estate-internal", "library", "design", "files"), "/notes/dataset.json")
    assert store.get(("estate-internal", "library", "authoring", "files"), "/evaluators/evaluator.py") is None
    assert store.get(("estate-internal", "library", "authoring", "files"), "/SKILL.md")
    assert store.get(("other-tenant", "library", "design", "files"), "/dataset.json")
    assert store.get(("other-tenant", "library", "design", "files"), "/evaluators/judge_prompt.txt")
    assert store.get(("estate-internal", "library", "design", "passages"), "/dataset.json#0") is None
    assert store.get(("estate-internal", "library", "design", "passages"),
                     "/frontend_design_evaluator.py#0")
