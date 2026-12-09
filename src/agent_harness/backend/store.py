"""LangGraph's Postgres store, for the durable mounts and the attempt fence, and its vector index.

One row per item, in the same database as the agent server's checkpointer (LangGraph's `AsyncPostgresSaver`).
`setup()` runs the store's own migrations; it is idempotent. Given embeddings, the store indexes the `text`
field of what it holds with pgvector, which only `VectorBackend`'s passages carry. The dimensions are fixed
by the first `setup()`: a different embedding model means a new index and re-embedding.
"""

from contextlib import contextmanager

INDEXED = ["text"]  # the one field the index embeds: only VectorBackend's passages carry it


def fleet_embeddings(base_url: str, model: str, *, dimensions: int | None = None):
    """An embedding model served on the fleet (vLLM's OpenAI-compatible /v1/embeddings). `dimensions` is asked for
    on every request: a Matryoshka model (Nemotron-3-Embed) then returns its first `dimensions`, re-normalised."""
    from langchain_openai import OpenAIEmbeddings
    return OpenAIEmbeddings(model=model, base_url=base_url, api_key="unused", check_embedding_ctx_length=False,
                            dimensions=dimensions)


@contextmanager
def postgres_store(dsn: str, *, embeddings=None, dims: int | None = None):
    from langgraph.store.postgres import PostgresStore
    if (embeddings is None) != (dims is None):
        raise ValueError("embeddings and their dimensions are given together")
    index = {"dims": dims, "embed": embeddings, "fields": INDEXED} if embeddings is not None else None
    with PostgresStore.from_conn_string(dsn, index=index) as store:
        store.setup()
        yield store


def server_index(env=None):
    """The vector index agent-protocol opens its store with
    (`APS_STORE_INDEX=agent_harness.backend.store:server_index`): the fleet's embedding model as `HARNESS_EMBED_*`
    names it (`settings.HarnessSettings`). None without `HARNESS_EMBED_URL`: nothing is searched by meaning."""
    from agent_harness.settings import HarnessSettings
    settings = HarnessSettings.from_env(env)
    embeddings = settings.embeddings()
    return {"dims": settings.embed_dims, "embed": embeddings, "fields": INDEXED} if embeddings is not None else None
