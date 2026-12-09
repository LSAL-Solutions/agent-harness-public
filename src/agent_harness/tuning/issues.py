"""Issues: failures grouped by agent, kind and detail, each with its traces and where its fix stands.

An issue is a file in the store under `("aps", "tuning", "issues")`, at `/<id>.json`, which the harness engineer
reads at `/issues/`:

| Key | What |
|---|---|
| `id`, `agent`, `kind`, `detail` | what failed (`signals.py`), in which agent |
| `status` | `open`; `proposed` (a draft PR waits for review); `closed` (its fix merged); `dismissed` (not a defect) |
| `count`, `first_seen`, `last_seen` | how often, and when |
| `traces`, `evidence` | the latest ten traces' paths (under `/traces/`), and the latest three excerpts |
| `fix` | the proposed fix: repository, PR number and URL, when |
| `closed_at`, `reopened`, `note` | when it closed, how often it came back, and the last word on it |

`scan` reads the traces agent-protocol kept since the last scan (by their `ts`; `/_scan.json` keeps where it
stopped), adds each failure to its issue, and drops traces older than `keep_days`. **A closed issue that shows up again after it
closed opens again** (`reopened`): its regression came back. A dismissed one stays dismissed.

**It never reads a held-out run.** A trace whose `metadata.eval_split` is `heldout` (scripts/run_evals.py sets it on the
runs of an eval dataset's held-out split) is skipped: it makes no issue and no evidence, and the scan counts it in
`skipped_heldout`. A failure on the held-out split must not reach the loop that fixes the harness, or the split stops
being held out (docs/EVALS.md).
"""

import hashlib
import json
import re
import time
from datetime import UTC, datetime, timedelta

from agent_harness.backend.namespaces import TRACES
from agent_harness.backend.namespaces import TUNING_ISSUES as ISSUES
from agent_harness.tuning.signals import signals

CURSOR = "/_scan.json"
STATUSES = ("open", "proposed", "closed", "dismissed")
KEPT_TRACES, KEPT_EVIDENCE = 10, 3
HELDOUT_KEY, HELDOUT = "eval_split", "heldout"      # a run's config metadata marks a held-out eval run


def now():
    return datetime.now(UTC).isoformat()


def as_file(value, created_at=None):
    """`value` as a file Deep Agents' `StoreBackend` reads."""
    at = now()
    return {"content": json.dumps(value, ensure_ascii=False, indent=1), "encoding": "utf-8",
            "created_at": created_at or at, "modified_at": at}


def from_file(item):
    return json.loads(item.value["content"])


def issue_id(agent, signal):
    """`<agent>--<kind>--<detail, slugged>-<hash>`: readable, and distinct for distinct details."""
    slug = re.sub(r"[^a-z0-9]+", "-", signal.detail.lower()).strip("-")[:48] or "x"
    digest = hashlib.sha256(f"{agent}\0{signal.kind}\0{signal.detail}".encode()).hexdigest()[:8]
    return f"{agent}--{signal.kind}--{slug}-{digest}"


async def read(store, key):
    item = await store.aget(ISSUES, key)
    return from_file(item) if item is not None else None


async def write(store, key, value):
    await store.aput(ISSUES, key, as_file(value), index=False)


async def issues(store, status=None):
    """Every issue, or those with `status`, most frequent first."""
    found, offset = [], 0
    while batch := await store.asearch(ISSUES, limit=200, offset=offset):
        found += [from_file(i) for i in batch if i.key != CURSOR]
        offset += len(batch)
    return sorted((i for i in found if status in (None, i["status"])), key=lambda i: -i["count"])


def summary(issue):
    return {k: issue[k] for k in ("id", "agent", "kind", "detail", "status", "count", "last_seen", "reopened")}


async def scan(store, *, keep_days=30, batch=500):
    """Fold the traces kept since the last scan into their issues; returns what changed and what is open."""
    cursor = await read(store, CURSOR) or {"through": 0}
    through = cursor["through"]
    found, offset = [], 0
    # The store's filters compare numbers (as Postgres's JSONB does), so traces carry `ts` in epoch seconds.
    while page := await store.asearch(TRACES, filter={"ts": {"$gt": through}}, limit=batch, offset=offset):
        found += [(i.value["ts"], i.value.get("created_at") or "", i.key, from_file(i)) for i in page]
        offset += len(page)
    touched, new, reopened, skipped = {}, [], [], 0
    for ts, created_at, path, trace in sorted(found, key=lambda t: t[0]):
        if (trace.get("metadata") or {}).get(HELDOUT_KEY) == HELDOUT:
            skipped += 1                           # not read: the cursor moves past it, and that is all that is kept of it
            through = max(through, ts)
            continue
        agent = (trace.get("agent") or "unknown").partition("@")[0]
        for signal in {(s.kind, s.detail): s for s in signals(trace)}.values():   # once per trace
            key = issue_id(agent, signal)
            issue = touched.get(key) or await read(store, f"/{key}.json")
            if issue is None:
                issue = {"id": key, "agent": agent, "kind": signal.kind, "detail": signal.detail,
                         "status": "open", "count": 0, "first_seen": created_at, "last_seen": created_at,
                         "traces": [], "evidence": [], "fix": None, "closed_at": None, "reopened": 0, "note": ""}
                new.append(key)
            elif issue["status"] == "closed" and created_at > (issue["closed_at"] or ""):
                issue.update(status="open", reopened=issue["reopened"] + 1,
                             note=f"came back after it closed: /traces{path}")
                reopened.append(key)
            issue["count"] += 1
            issue["last_seen"] = max(issue["last_seen"], created_at)
            issue["traces"] = [*issue["traces"], f"/traces{path}"][-KEPT_TRACES:]
            issue["evidence"] = [*issue["evidence"], signal.evidence][-KEPT_EVIDENCE:]
            touched[key] = issue
        through = max(through, ts)
    for key, issue in touched.items():
        await write(store, f"/{key}.json", issue)
    await write(store, CURSOR, {"through": through, "at": now()})
    dropped = await prune(store, keep_days)
    return {"scanned": len(found), "skipped_heldout": skipped, "new": new, "reopened": reopened, "updated": sorted(touched),
            "dropped": dropped, "open": [summary(i) for i in await issues(store, "open")]}


async def prune(store, keep_days):
    """Drop traces older than `keep_days`: the issues keep their own counts and excerpts."""
    cutoff = time.time() - timedelta(days=keep_days).total_seconds()
    old, offset = [], 0
    while page := await store.asearch(TRACES, filter={"ts": {"$lt": cutoff}}, limit=500, offset=offset):
        old += [i.key for i in page]
        offset += len(page)
    for key in old:
        await store.adelete(TRACES, key)
    return len(old)


async def update(store, issue_id_, status, note="", fix=None):
    """Move an issue on: `proposed` with its fix, `closed` once the fix merged, `dismissed` when it is no defect,
    or back to `open`."""
    if status not in STATUSES:
        raise ValueError(f"status is one of {', '.join(STATUSES)}")
    issue = await read(store, f"/{issue_id_}.json")
    if issue is None:
        raise LookupError(f"no issue {issue_id_}")
    issue.update(status=status, note=note or issue["note"])
    if fix is not None:
        issue["fix"] = {**fix, "at": now()}
    if status == "closed":
        issue["closed_at"] = now()
    await write(store, f"/{issue_id_}.json", issue)
    return summary(issue)
