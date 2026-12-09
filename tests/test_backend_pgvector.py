"""The backend on LangGraph's PostgresStore with a pgvector index: the production store.

Set HARNESS_TEST_PGVECTOR_DSN to a database where the connecting user may create the vector extension.
"""

import os
import uuid

import pytest

pytest.importorskip("deepagents")
pytest.importorskip("langgraph.store.postgres")

DSN = os.environ.get("HARNESS_TEST_PGVECTOR_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="set HARNESS_TEST_PGVECTOR_DSN to a Postgres with pgvector")

CONCEPTS = {"pass": 0, "rush": 0, "pressure": 0, "sacks": 0, "weather": 1, "rain": 1, "snow": 1, "salary": 2, "cap": 2}


def embed(texts):
    vectors = []
    for text in texts:
        vector = [0.0, 0.0, 0.0, 0.05]
        for word in text.lower().replace(".", " ").replace(":", " ").replace("?", " ").split():
            if word in CONCEPTS:
                vector[CONCEPTS[word]] += 1.0
        vectors.append(vector)
    return vectors


def test_files_are_found_by_meaning_in_postgres_and_edits_and_deletes_keep_up():
    from deepagents.backends import StateBackend

    from agent_harness.backend import HarnessBackend, MountTable, VectorBackend, namespace
    from agent_harness.backend.store import postgres_store

    tenant = "t" + uuid.uuid4().hex[:12]
    with postgres_store(DSN, embeddings=embed, dims=4) as store:
        backend = HarnessBackend(MountTable(StateBackend(), {
            "/knowledge/": VectorBackend(store, namespace(tenant, "knowledge", "football")),
            "/memories/": VectorBackend(store, namespace(tenant, "agent", "football"))}))
        assert backend.write("/knowledge/week9.md", "Edge pressure: four sacks off the left side.").error is None
        assert backend.write("/knowledge/forecast.md", "Rain early, snow by the fourth quarter.").error is None
        assert backend.write("/memories/budget.md", "The salary cap leaves room for one signing.").error is None
        found = backend.search("how did the pass rush do?")["results"]
        assert found[0]["path"] == "/knowledge/week9.md" and found[0]["score"] > found[-1]["score"]
        assert backend.search("weather", "/knowledge/")["results"][0]["path"] == "/knowledge/forecast.md"
        assert backend.search("cap space")["results"][0]["path"] == "/memories/budget.md"
        assert backend.edit("/knowledge/week9.md", "four sacks off the left side", "a quiet day").occurrences == 1
        assert all("four sacks" not in r["text"] for r in backend.search("pass rush")["results"])
        assert "can't be deleted" in backend.delete("/knowledge/forecast.md").error   # a durable mount
        assert backend.read("/knowledge/forecast.md").file_data["content"].startswith("Rain early")
        # the mount stores paths without its prefix; passages are keyed by path and number
        item = store.get((tenant, "knowledge", "football", "passages"), "/week9.md#0")
        assert item.value == {"path": "/week9.md", "lines": [1, 1], "text": "Edge pressure: a quiet day."}

