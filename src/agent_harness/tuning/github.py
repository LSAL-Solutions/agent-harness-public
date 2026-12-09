"""Draft pull requests for the tuning loop's fixes, through a GitHub App whose key the server holds.

The App's key stays in the server's environment and never reaches a model: each proposal mints a short-lived
installation token (`app_token`). The in-cluster GitHub MCP server stays read-only; this is the loop's one write.

| Variable | What |
|---|---|
| `HARNESS_GITHUB_APP_ID`, `HARNESS_GITHUB_APP_KEY` | the App's id and its private key (PEM) |
| `HARNESS_GITHUB_APP_INSTALLATION_ID` | optional: the installation; otherwise the repository's installation is looked up |

`propose` works on a base branch as it is now (the loop's `HARNESS_TUNING_BASE`, `development` by default; with no
base it is the repository's default branch):
1. each edit replaces text in its file at the base's head, and the text must appear exactly once, or the call
   fails naming the edit and nothing is written;
2. each new file must not exist yet;
3. one commit with every change goes on a new branch cut from that head, and a **draft** PR asks to merge it into
   the base. The PR's body says which base.

A repository without the base branch falls back to its default branch: the result says so (`fallback`) and so does
the PR's body. That never fails a proposal.

It never merges: a person reviews the PR, and merges it or not.
"""

import base64
import re
import time

import httpx

API = "https://api.github.com"


class ProposalError(ValueError):
    """A proposal that can't be applied as it is: the message says which edit or file, and why."""


def checked_path(path):
    if not isinstance(path, str) or not path or path.startswith("/") or ".." in path.split("/"):
        raise ProposalError(f"{path!r}: a path inside the repository, without a leading / or ..")
    return path


def checked_branch(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]*", name) or ".." in name:
        raise ProposalError(f"{name!r}: a branch name, such as development")
    return name


async def app_token(env, repo, *, prefix="HARNESS_GITHUB_APP", transport=None):
    """An installation token for `repo`, minted from the App's key in `env`: `<prefix>_ID`, `<prefix>_KEY` and,
    optionally, `<prefix>_INSTALLATION_ID` (the repository's installation is looked up otherwise)."""
    import jwt

    app_id, key = env.get(f"{prefix}_ID"), env.get(f"{prefix}_KEY")
    if not app_id or not key:
        raise LookupError(f"no GitHub App: set {prefix}_ID and {prefix}_KEY")
    issued = int(time.time())
    assertion = jwt.encode({"iat": issued - 60, "exp": issued + 540, "iss": str(app_id)}, key, algorithm="RS256")
    headers = {"Authorization": f"Bearer {assertion}", "Accept": "application/vnd.github+json"}
    async with httpx.AsyncClient(base_url=API, headers=headers, transport=transport, timeout=30) as client:
        installation = env.get(f"{prefix}_INSTALLATION_ID")
        if not installation:
            found = await client.get(f"/repos/{repo}/installation")
            found.raise_for_status()
            installation = found.json()["id"]
        minted = await client.post(f"/app/installations/{installation}/access_tokens")
        minted.raise_for_status()
        return minted.json()["token"]


async def propose(token, repo, *, branch, title, body, base=None, edits=(), files=(), transport=None):
    """Open a draft PR on `repo` with `edits` (`{path, old, new}`) and new `files` (`{path, content}`), made from
    `base`'s head and asking to merge into it. A `base` the repository doesn't have, and `None`, give its default
    branch (only the missing one is a `fallback`). Returns `{repo, number, url, branch, base, fallback}`, where `base`
    is the branch the PR went to."""
    if not edits and not files:
        raise ProposalError("a proposal changes at least one file")
    wanted = checked_branch(base) if base is not None else None
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    async with httpx.AsyncClient(base_url=API, headers=headers, transport=transport, timeout=30) as client:

        async def call(method, path, *, missing=False, **kwargs):
            response = await client.request(method, path, **kwargs)
            if missing and response.status_code == 404:
                return None
            if response.status_code >= 400:
                raise httpx.HTTPStatusError(f"GitHub {method} {path}: {response.status_code} {response.text[:300]}",
                                            request=response.request, response=response)
            return response.json()

        found = await call("GET", f"/repos/{repo}/git/ref/heads/{wanted}", missing=True) if wanted else None
        if found is not None:
            into, fallback = wanted, False
        else:
            into = (await call("GET", f"/repos/{repo}"))["default_branch"]
            found = await call("GET", f"/repos/{repo}/git/ref/heads/{into}")
            fallback = wanted is not None
        head = found["object"]["sha"]
        tree = (await call("GET", f"/repos/{repo}/git/commits/{head}"))["tree"]["sha"]

        async def content(path):
            response = await client.get(f"/repos/{repo}/contents/{path}", params={"ref": head})
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return base64.b64decode(response.json()["content"]).decode()

        changed = {}
        for i, edit in enumerate(edits, 1):
            path = checked_path(edit.get("path"))
            old, new = edit.get("old"), edit.get("new")
            if not isinstance(old, str) or not old or not isinstance(new, str):
                raise ProposalError(f"edit {i} ({path}): old is the exact text to replace, new what replaces it")
            if path not in changed:
                changed[path] = await content(path)
                if changed[path] is None:
                    raise ProposalError(f"edit {i}: {path} doesn't exist on {into}; add it as a new file")
            count = changed[path].count(old)
            if count != 1:
                raise ProposalError(f"edit {i} ({path}): the text to replace appears {count} times on {into}; "
                                    "give it exactly once, with enough lines around it")
            changed[path] = changed[path].replace(old, new, 1)
        for new_file in files:
            path = checked_path(new_file.get("path"))
            if path in changed or await content(path) is not None:
                raise ProposalError(f"{path} already exists on {into}: change it with an edit")
            changed[path] = new_file.get("content") or ""
        entries = [{"path": p, "mode": "100644", "type": "blob", "content": c} for p, c in changed.items()]
        new_tree = (await call("POST", f"/repos/{repo}/git/trees", json={"base_tree": tree, "tree": entries}))["sha"]
        commit = (await call("POST", f"/repos/{repo}/git/commits",
                             json={"message": title, "tree": new_tree, "parents": [head]}))["sha"]
        await call("POST", f"/repos/{repo}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": commit})
        says = (f"Base branch: `{into}`, the default branch: `{wanted}` doesn't exist in `{repo}`, so there is no "
                f"branch to stage this on and merging it lands on `{into}` directly." if fallback
                else f"Base branch: `{into}`.")
        pr = await call("POST", f"/repos/{repo}/pulls",
                        json={"title": title, "head": branch, "base": into, "body": f"{body}\n\n{says}", "draft": True})
        return {"repo": repo, "number": pr["number"], "url": pr["html_url"], "branch": branch, "base": into,
                "fallback": fallback}
