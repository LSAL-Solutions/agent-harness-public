"""Take files the agents keep in agent-protocol's store out of the cluster: a tar.gz of one namespace's files, on
stdout or into a directory. The general team's skill evaluations (`workflows/skill-corpus`) are the reason: the team
writes them to its knowledge base, and a person takes them from there to upload to LangSmith.

    python -m agent_harness.backend.export <tenant> <kind> <name> [--prefix /skill-evals/] [--out DIR]

`kind` and `name` name the namespace: `knowledge general` is the general team's knowledge base (`/knowledge/` to its
agents), `library marketing` one skill library's corpus (`/library/marketing/`), `team general` the team's memory
(`/memories/team/`). Without `--out` the archive goes to stdout, so it can come straight out of the server's pod:

    kubectl -n agent-harness exec deploy/agent-server -- python -m agent_harness.backend.export \\
        estate-internal knowledge general --prefix /skill-evals/ > skill-evals.tar.gz

It reads `APS_DATABASE`, the store the server keeps, and only reads.
"""

import argparse
import io
import os
import sys
import tarfile
import time
from pathlib import Path, PurePosixPath

from deepagents.backends import StoreBackend

KINDS = ("knowledge", "library", "team")


def files(store, tenant_id, kind, name, prefix="/"):
    """`(path, bytes)` for each file under `prefix` in `(tenant, kind, name)`, in path order."""
    if kind not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    prefix = "/" + prefix.strip("/") + "/" if prefix.strip("/") else "/"
    where = (tenant_id, kind, name) if kind == "team" else (tenant_id, kind, name, "files")   # a team's memory is plain
    backend = StoreBackend(store=store, namespace=lambda _runtime: where)
    found = backend.glob("**", path=prefix)
    if found.error:
        raise LookupError(found.error)
    paths = sorted({m["path"] for m in found.matches or [] if not m.get("is_dir")})
    for reply in backend.download_files(paths):
        if reply.error or reply.content is None:
            raise LookupError(f"{reply.path}: {reply.error or 'no content'}")
        yield reply.path, reply.content


def archive(found, out):
    """Write `(path, bytes)` pairs to `out` as a tar.gz, each at its path without the leading slash."""
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for path, content in found:
            info = tarfile.TarInfo(PurePosixPath(path).relative_to("/").as_posix())
            info.size, info.mtime, info.mode = len(content), int(time.time()), 0o644
            tar.addfile(info, io.BytesIO(content))


def main(argv=None):
    from agent_harness.backend.store import postgres_store

    parser = argparse.ArgumentParser(prog="python -m agent_harness.backend.export",
                                     description="Write a store namespace's files out as a tar.gz.")
    parser.add_argument("tenant")
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("name")
    parser.add_argument("--prefix", default="/", help="only the files under this path, such as /skill-evals/")
    parser.add_argument("--out", help="a directory to write the files into, instead of a tar.gz on stdout")
    args = parser.parse_args(argv)
    dsn = os.environ.get("APS_DATABASE")
    if not dsn:
        raise SystemExit("set APS_DATABASE: agent-protocol's Postgres, where the files are kept")
    with postgres_store(dsn) as store:
        found = list(files(store, args.tenant, args.kind, args.name, args.prefix))
    if args.out:
        for path, content in found:
            target = Path(args.out) / PurePosixPath(path).relative_to("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    else:
        archive(found, sys.stdout.buffer)
    print(f"{len(found)} files from {args.tenant}/{args.kind}/{args.name}{args.prefix}", file=sys.stderr)


if __name__ == "__main__":
    main()
