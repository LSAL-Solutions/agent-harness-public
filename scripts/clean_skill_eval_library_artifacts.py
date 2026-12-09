"""Remove evaluation datasets and evaluators mistakenly stored in estate-internal skill libraries."""

import os

from deepagents.backends import StoreBackend

TENANT = "estate-internal"


def clean(store):
    """Delete root datasets and evaluator trees from this tenant's library files and passage indexes."""
    removed = 0
    namespaces = store.list_namespaces(prefix=(TENANT, "library"))
    for namespace in namespaces:
        if len(namespace) != 4 or namespace[-1] != "files":
            continue
        backend = StoreBackend(store=store, namespace=lambda _runtime, where=namespace: where)
        found = backend.glob("**", path="/")
        if found.error:
            raise LookupError(found.error)
        paths = sorted({match["path"] for match in found.matches or []
                        if not match.get("is_dir") and
                        (match["path"] == "/dataset.json" or match["path"].startswith("/evaluators/"))})
        passages = (*namespace[:-1], "passages")
        for path in paths:
            for item in store.search(passages, filter={"path": path}, limit=10_000):
                store.delete(passages, item.key)
            store.delete(namespace, path)
            removed += 1
    return removed


def main():
    from agent_harness.backend.store import postgres_store

    dsn = os.environ.get("APS_DATABASE")
    if not dsn:
        raise SystemExit("set APS_DATABASE: agent-protocol's Postgres, where the library files are kept")
    with postgres_store(dsn) as store:
        removed = clean(store)
    print(f"Removed {removed} evaluation artifacts from {TENANT} libraries")


if __name__ == "__main__":
    main()
