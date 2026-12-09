"""`fetch_repository` (`harness.sandbox`): a GitHub repository's files in the team's sandbox, to read with the file
tools and run with `execute`.

The server fetches the repository itself, through GitHub's REST API: the commit the ref names (a branch, tag or
commit; the default branch when none), then that commit's archive. With a GitHub App set (below) it reads as the
App's installation, so the private repositories the App is installed on are reachable, and public ones count against
the installation's rate limit; without one it reads public repositories anonymously. The token stays in the server:
only the files reach the sandbox, never the token, and never the model.

It keeps the files under `path` when one is given (a directory of a large repository), packs them into one archive,
sends that into the sandbox and unpacks it at `/workspace/repos/<owner>/<repo>/` (`<repo>@<ref>` when a ref is named,
so two versions can sit side by side), in place of what was there, with `.fetched.json` beside the files: the
repository, the ref, the commit, its date, the path and when it was fetched. Asked again for the commit that is
already there, it says so and fetches nothing. Symbolic links and other special files are left out.

| Variable | Default | What |
|---|---|---|
| `HARNESS_REPOS_GITHUB_APP_ID`, `HARNESS_REPOS_GITHUB_APP_KEY` | unset | the GitHub App the server reads repositories as, and its private key (PEM) |
| `HARNESS_REPOS_GITHUB_APP_INSTALLATION_ID` | unset | the App's installation; looked up for each repository's owner otherwise |
| `HARNESS_REPOS_MAX_BYTES` | 512 MiB | the most a repository's archive may download |
| `HARNESS_REPOS_MAX_FILES_BYTES` | 1 GiB | the most the files kept may add up to, unpacked |
"""

import asyncio
import json
import os
import re
import shlex
import tarfile
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from langchain.tools import tool

API = "https://api.github.com"
PREFIX = "HARNESS_REPOS_GITHUB_APP"
MAX_BYTES, MAX_FILES_BYTES = 512 * 2**20, 2**30
REPOSITORY = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
REF = re.compile(r"^[A-Za-z0-9._/+-]{1,200}$")
PATH = re.compile(r"^[^\x00]{1,500}$")
_tokens = {}  # installation (or owner) -> (token, when it stops being used)


class NotFetched(Exception):
    """Why a repository wasn't fetched, in a sentence the model can act on."""


async def _token(env, repository, transport):
    """The App's installation token for `repository`, kept for 45 minutes; None without an App, or when the App
    isn't installed for the repository's owner (public repositories are read anonymously then)."""
    import httpx

    if not env.get(f"{PREFIX}_ID"):
        return None
    key = env.get(f"{PREFIX}_INSTALLATION_ID") or repository.split("/")[0].lower()
    kept = _tokens.get(key)
    if kept and kept[1] > time.monotonic():
        return kept[0]
    from agent_harness.tuning.github import app_token
    try:
        token = await app_token(env, repository, prefix=PREFIX, transport=transport)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            return None
        raise
    _tokens[key] = (token, time.monotonic() + 45 * 60)
    return token


def _repack(archive, packed, path, keep):
    """Copy the archive's regular files, under `path` when given, into `packed` with paths relative to the
    repository; returns (files, bytes, left out)."""
    files = total = left = 0
    with tarfile.open(archive, "r:gz") as source, tarfile.open(packed, "w:gz") as out:
        for member in source:
            top, _, relative = member.name.partition("/")
            if not relative or not top:
                continue
            if path and relative != path and not relative.startswith(path + "/"):
                continue
            if member.isdir():
                continue
            if not member.isfile() or relative.startswith("/") or ".." in PurePosixPath(relative).parts:
                left += 1
                continue
            total += member.size
            if total > keep:
                raise NotFetched(f"its files add up to more than {keep} bytes; fetch one of its directories with path")
            info = tarfile.TarInfo(relative)
            info.size, info.mtime = member.size, member.mtime
            info.mode = 0o755 if member.mode & 0o111 else 0o644
            out.addfile(info, source.extractfile(member))
            files += 1
    return files, total, left


def _send(sandbox, packed, staged):
    with open(packed, "rb") as stream:
        sandbox.upload_stream(staged, stream, timeout=900)


def _already(sandbox, dest, sha, path):
    """What `.fetched.json` says is at `dest`, when it is this commit and covers `path`."""
    found = sandbox.download_files([f"{dest}/.fetched.json"])[0]
    if found.error or not found.content:
        return None
    try:
        note = json.loads(found.content)
    except ValueError:
        return None
    if note.get("commit") == sha and (not note.get("path") or note.get("path") == path):
        return note
    return None


async def fetch(sandbox, repository, ref="", path="", *, env=None, transport=None):
    """Fetch `repository` (owner/name) at `ref`, keeping `path`, into `sandbox`; returns what the tool says."""
    import httpx

    env = os.environ if env is None else env
    repository = repository.strip().removeprefix("https://github.com/").strip("/").removesuffix(".git")
    ref, path = ref.strip(), path.strip().strip("/")
    if not REPOSITORY.match(repository):
        return "Not fetched: give the repository as owner/name, such as lcoleman0422/quantmodel."
    if ref and (not REF.match(ref) or ".." in ref):
        return f"Not fetched: {ref!r} isn't a branch, tag or commit name."
    if path and (not PATH.match(path) or ".." in PurePosixPath(path).parts):
        return f"Not fetched: {path!r} isn't a directory inside the repository."
    limit = int(env.get("HARNESS_REPOS_MAX_BYTES") or MAX_BYTES)
    keep = int(env.get("HARNESS_REPOS_MAX_FILES_BYTES") or MAX_FILES_BYTES)
    root = sandbox.root
    dest = f"{root}/repos/{repository}" + (f"@{ref.replace('/', '-')}" if ref else "")
    try:
        token = await _token(env, repository, transport)
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "agent-harness fetch_repository",
                   **({"Authorization": f"Bearer {token}"} if token else {})}
        async with httpx.AsyncClient(base_url=API, headers=headers, transport=transport, timeout=60,
                                     follow_redirects=True) as client:
            found = await client.get(f"/repos/{repository}/commits/{ref or 'HEAD'}")
            if found.status_code in (401, 403, 404, 422):
                reach = ("the harness's GitHub App can't read it, or it doesn't exist" if token else
                         "it is private or doesn't exist, and the server has no GitHub App to read private ones")
                return f"Not fetched: {repository}{'@' + ref if ref else ''} wasn't found: {reach}."
            found.raise_for_status()
            commit = found.json()
            sha, date = commit["sha"], commit["commit"]["committer"]["date"]
            note = await asyncio.to_thread(_already, sandbox, dest, sha, path)
            if note is not None:
                return (f"Already in the sandbox: {repository} at {sha[:12]} ({ref or 'its default branch'}, committed "
                        f"{date}) is at {dest}/, fetched {note.get('fetched')}. Read it there with ls, glob, grep and "
                        f"read_file, and run commands with execute (cd {dest}).")
            with tempfile.TemporaryDirectory(prefix="fetch-repository-") as scratch:
                archive, packed = Path(scratch) / "archive.tar.gz", Path(scratch) / "files.tar.gz"
                size = 0
                async with client.stream("GET", f"/repos/{repository}/tarball/{sha}") as response:
                    response.raise_for_status()
                    with archive.open("wb") as out:
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > limit:
                                return (f"Not fetched: {repository}'s archive is larger than {limit} bytes; fetch "
                                        "one of its directories with path.")
                            out.write(chunk)
                files, total, left = await asyncio.to_thread(_repack, archive, packed, path, keep)
                if not files:
                    return f"Not fetched: {repository} at {sha[:12]} has no files under {path or 'its root'}."
                staged = f"{root}/.harness/fetch/{uuid.uuid4().hex}.tar.gz"
                unpacking = f"{dest}.{uuid.uuid4().hex[:8]}"
                await asyncio.to_thread(_send, sandbox, packed, staged)
        q = shlex.quote
        done = await asyncio.to_thread(
            sandbox.run, f"mkdir -p {q(unpacking)} && tar -xzf {q(staged)} -C {q(unpacking)} && rm -f {q(staged)} "
                         f"&& rm -rf {q(dest)} && mv {q(unpacking)} {q(dest)}", timeout=900)
        if done.exit_code != 0:
            await asyncio.to_thread(sandbox.run, f"rm -rf {q(unpacking)} {q(staged)}", timeout=120)
            return f"Not fetched: unpacking {repository} in the sandbox failed: {done.output.strip()[-600:]}"
        fetched = datetime.now(UTC).isoformat(timespec="seconds")
        note = {"repository": repository, "ref": ref or None, "commit": sha, "committed": date, "path": path or None,
                "fetched": fetched}
        await asyncio.to_thread(sandbox.upload_files, [(f"{dest}/.fetched.json", json.dumps(note, indent=1).encode())])
    except NotFetched as why:
        return f"Not fetched: {repository} at {ref or 'its default branch'}: {why}"
    except (httpx.HTTPError, OSError, tarfile.TarError, RuntimeError) as error:
        return f"Not fetched: {type(error).__name__}: {error}"
    only = f", only {path}/" if path else ""
    left_out = f"; {left} links and special files left out" if left else ""
    return (f"Fetched {repository} at {sha[:12]} ({ref or 'its default branch'}, committed {date}) into {dest}/: "
            f"{files} files, {total / 2**20:.1f} MB{only}{left_out}. Read it there with ls, glob, grep and read_file, "
            f"and run commands with execute (cd {dest}).")


def repository_tools(sandbox, env=None, *, transport=None):
    """`fetch_repository` into `sandbox` (a `TeamSandbox` or an `AgentSandbox`). `env`: where it reads its settings
    (the process's environment by default); `transport`: httpx's, for tests."""

    @tool
    async def fetch_repository(repository: str, ref: str = "", path: str = "") -> str:
        """Put a GitHub repository's files in your team's sandbox, under /workspace/repos/<owner>/<repo>/, to read
        with ls, glob, grep and read_file and to run with execute. Use it for anything a codebase answers: the
        estate's own projects (their repositories are private, so the web knows nothing about them) and the upstream
        repositories of imported skills. What one teammate fetched the others can read at the same path.

        Args:
            repository: owner/name, such as lcoleman0422/quantmodel or pytorch/pytorch.
            ref: a branch, tag or commit; the default branch when empty. Fetch two refs to compare them.
            path: one directory to keep, for a large repository, such as .claude/skills in pytorch/pytorch.
        """
        return await fetch(sandbox, repository, ref, path, env=env, transport=transport)

    fetch_repository.metadata = {"harness": {"effect": "read", "egress": ["api.github.com", "codeload.github.com"]}}
    return (fetch_repository,)
