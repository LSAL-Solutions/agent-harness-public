"""Axis Learning's household, read through Axis's own server, for Axis's agents: the `/axis/` mount.

Axis seals a household's guides with its own keys, and the harness never holds them: every read asks
Axis's internal read API (`HARNESS_AXIS_URL`, with the harness's key, `HARNESS_AXIS_KEY`) for one household, and
Axis unseals it. The household is the one the run acts for. Axis calls the agent server with its platform key and
names the household as the run's visitor (`X-Visitor-Id`), so the run acts for `axis-learning/<household>`
(agent-protocol's identity); a run for anyone else reads nothing, and says so.

| Mount | Path | What |
|---|---|---|
| `/axis/` (`AxisBackend`, the `axis` memory scope) | `/README.md` | the household's guides, one line each |
| | `/guides/<id>.json` | a guide as the app has it, a draft being written from photos included |

Read-only (`Mount(writable=False)`). Photos are not read back: Axis sends a page's photo in the run's own messages, as
Deep Agents' standard image block (`middleware.images`). Axis's API answers:

    GET /harness/guides                         {"guides": [{"id", "title", "subject", "week", "due", "status",
                                                              "updated"}]}
    GET /harness/guides/<id>                    the guide's document (JSON)

each with `Authorization: Bearer <key>` and `X-Axis-Household: <household>`.
"""

import json
import re
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from deepagents.backends.protocol import (
    BackendProtocol, FileDownloadResponse, GlobResult, GrepResult, LsResult, ReadResult,
)
from deepagents.backends.utils import _glob_search_files, grep_matches_from_files, slice_read_response

PLATFORM = "axis-learning"
_GUIDE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
MAX_BYTES = 4 << 20  # a household's guides; Axis sends nothing near this


class AxisRefusal(Exception):
    """What Axis, or the run, wouldn't allow: the operation's error, in words."""


def household_of(runtime):
    """The household a run acts for: `axis-learning/<household>` (an Axis platform call naming its visitor)."""
    from agent_harness.middleware.platforms import platform_of
    user = getattr(getattr(runtime, "server_info", None), "user", None)
    acting_for = user.get("acting_for") if isinstance(user, dict) else getattr(user, "acting_for", None)
    if platform_of(runtime) != PLATFORM or not isinstance(acting_for, str) or "/" not in acting_for:
        raise AxisRefusal("the Axis mounts are read only in Axis Learning's calls for a household")
    visitor = acting_for.partition("/")[2]
    try:
        return str(uuid.UUID(visitor))
    except ValueError:
        raise AxisRefusal("the Axis mounts are read only in Axis Learning's calls for a household") from None


def run_household():
    """The household the current run acts for (`langgraph.runtime.get_runtime`, as `StoreBackend` reads its
    namespace); refused outside a run."""
    from langgraph.runtime import get_runtime
    try:
        runtime = get_runtime()
    except Exception:
        runtime = None
    if runtime is None:
        raise AxisRefusal("the Axis mounts are read only in Axis Learning's calls for a household")
    return household_of(runtime)


class AxisServer:
    """Axis's internal read API, as the harness: `url` (`HARNESS_AXIS_URL`), `key` (`HARNESS_AXIS_KEY`).
    `opener(request, timeout)`: urllib's `urlopen` by default (tests stand in for it)."""

    def __init__(self, url, key, *, timeout=30.0, opener=None, household=None):
        """`household()`: whom a read is for, `run_household` by default."""
        self.url, self.key, self.timeout = url.rstrip("/"), key, timeout
        self.opener, self.household = opener or urlopen, household or run_household

    @classmethod
    def of(cls, url, key):
        """The server at `url`, or None when the deployment names none (or has no key for it)."""
        return cls(url, key) if url and key else None

    def get(self, path):
        """The bytes and media type at `path`, for the run's household."""
        request = Request(self.url + path, headers={"Authorization": f"Bearer {self.key}",
                                                    "X-Axis-Household": self.household()})
        try:
            with self.opener(request, timeout=self.timeout) as response:
                body = response.read(MAX_BYTES + 1)
                kind = response.headers.get("Content-Type", "application/octet-stream")
        except HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError(path) from None
            if exc.code in (401, 403):
                raise AxisRefusal("Axis refused the harness's key") from None
            raise AxisRefusal(f"Axis can't be read (HTTP {exc.code})") from None
        except (URLError, TimeoutError, OSError):
            raise AxisRefusal("Axis can't be reached") from None
        if len(body) > MAX_BYTES:
            raise AxisRefusal("Axis sent more than a guide can be")
        return body, kind

    def guides(self):
        found = json.loads(self.get("/harness/guides")[0]).get("guides")
        return [g for g in found if isinstance(g, dict) and _GUIDE_ID.fullmatch(str(g.get("id", "")))] \
            if isinstance(found, list) else []

    def guide(self, guide_id):
        return json.loads(self.get(f"/harness/guides/{quote(guide_id)}")[0])


def _entry(path, size=0, modified="", is_dir=False):
    return {"path": path, "is_dir": is_dir, "size": size, "modified_at": modified}


def _children(paths, path):
    """`ls` of `path` over a flat list of (file path, size, modified) tuples: its files and its directories."""
    prefix = path if path.endswith("/") else path + "/"
    entries, dirs = [], set()
    for key, size, modified in paths:
        if key.startswith(prefix):
            rest = key[len(prefix):]
            if "/" in rest:
                dirs.add(prefix + rest.split("/")[0] + "/")
            else:
                entries.append(_entry(key, size, modified))
    entries += [_entry(d, is_dir=True) for d in sorted(dirs)]
    return sorted(entries, key=lambda e: e["path"])


class AxisBackend(BackendProtocol):
    """The household's guides, as Axis has them, read through Axis's server: the `/axis/` mount. Writes never reach
    it (a read-only mount); Axis's refusals are each operation's error."""

    README = "/README.md"

    def __init__(self, server):
        self.server = server

    @staticmethod
    def _failed(result_type, exc):
        if isinstance(exc, FileNotFoundError):
            return result_type(error=f"File '{exc.args[0]}' not found")
        if isinstance(exc, AxisRefusal):
            return result_type(error=str(exc))
        return result_type(error=f"Axis can't be read ({type(exc).__name__})")

    def _readme(self, guides):
        lines = ["# This household's guides (Axis Learning)", "",
                 "Each guide is `guides/<id>.json`, as the app has it: its sections, questions and answer key, and,",
                 "while it is still being written from photos, its `draft`.",
                 "Read-only: the app changes guides, never this mount.", ""]
        for g in guides:
            what = " · ".join(str(g[k]) for k in ("subject", "week", "status") if g.get(k))
            lines.append(f"- `guides/{g['id']}.json`: {g.get('title') or g['id']}" + (f" ({what})" if what else ""))
        if not guides:
            lines.append("- (no guides yet)")
        return "\n".join(lines) + "\n"

    def _paths(self, guides):
        return [(self.README, 0, ""), *((f"/guides/{g['id']}.json", 0, str(g.get("updated") or "")) for g in guides)]

    def _text(self, path, guides=None):
        if path == self.README:
            return self._readme(self.server.guides() if guides is None else guides)
        found = re.fullmatch(r"/guides/([a-z0-9][a-z0-9-]{0,63})\.json", path)
        if not found:
            raise FileNotFoundError(path)
        return json.dumps(self.server.guide(found.group(1)), indent=1, ensure_ascii=False) + "\n"

    def ls(self, path):
        try:
            return LsResult(entries=_children(self._paths(self.server.guides()), path))
        except Exception as exc:
            return self._failed(LsResult, exc)

    def read(self, file_path, offset=0, limit=2000):
        try:
            text = self._text(file_path)
        except Exception as exc:
            return self._failed(ReadResult, exc)
        return slice_read_response({"content": text, "encoding": "utf-8"}, offset, limit)

    def _files(self):
        guides = self.server.guides()
        return {path: {"content": self._text(path, guides), "encoding": "utf-8"} for path, _, _ in self._paths(guides)}

    def grep(self, pattern, path=None, glob=None, *, max_count=None):
        try:
            return grep_matches_from_files(self._files(), pattern, path if path is not None else "/", glob,
                                           max_count=max_count)
        except Exception as exc:
            return self._failed(GrepResult, exc)

    def glob(self, pattern, path=None):
        try:
            paths = {p: (size, modified) for p, size, modified in self._paths(self.server.guides())}
            found = _glob_search_files({p: {"content": "", "encoding": "utf-8"} for p in paths}, pattern, path)
        except Exception as exc:
            return self._failed(GlobResult, exc)
        if found == "No files found":
            return GlobResult(matches=[])
        return GlobResult(matches=[_entry(p, *paths[p]) for p in found.split("\n") if p in paths])

    def download_files(self, paths):
        out = []
        for path in paths:
            try:
                out.append(FileDownloadResponse(path=path, content=self._text(path).encode()))
            except FileNotFoundError:
                out.append(FileDownloadResponse(path=path, error="file_not_found"))
            except Exception as exc:
                out.append(FileDownloadResponse(path=path, error=str(exc)))
        return out

