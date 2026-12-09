"""CPU allocation admission for typed tensor calculations. Models cannot waive it.

Plans estimate known operations, not arbitrary code. Admission is recomputed under
a per-container process/thread lock. Host/cgroup pressure is checked before reads.

A calculation that finds the lock held waits for it (`wait_seconds`) rather than being refused at once: a model that
asks for several calculations in one turn (the lab report writer asked for four `tensor_stats`, 2026-10-16) has them run
one after another, each a few seconds; only a wait that runs out is "another calculation holds the reservation".
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
import math
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import threading
import time

MIB = 1 << 20
_LOCK = threading.Lock()
_HOLDER = None   # the thread that holds `_LOCK`: a calculation inside a calculation would wait for itself


@dataclass(frozen=True)
class MemoryPolicy:
    floor_bytes: int = 512 * MIB
    floor_fraction: float = 0.20
    max_allocation_bytes: int = 256 * MIB
    safety_factor: int = 2
    wait_seconds: float = 30.0   # how long a calculation waits for the reservation another holds

    def __post_init__(self):
        if (self.floor_bytes < 0 or not 0 < self.floor_fraction < 1 or self.max_allocation_bytes <= 0
                or self.safety_factor < 2 or self.wait_seconds < 0):
            raise ValueError("Invalid tensor memory policy")

    @classmethod
    def from_env(cls):
        return cls(floor_bytes=int(os.environ.get("HARNESS_TENSOR_MEMORY_FLOOR_BYTES", 512 * MIB)),
                   floor_fraction=float(os.environ.get("HARNESS_TENSOR_MEMORY_FLOOR_FRACTION", "0.20")),
                   max_allocation_bytes=int(os.environ.get("HARNESS_TENSOR_MAX_ALLOCATION_BYTES", 256 * MIB)),
                   wait_seconds=float(os.environ.get("HARNESS_TENSOR_RESERVATION_WAIT_SECONDS", "30")))


def _unescape(path):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), path)


def memory_snapshot(proc=Path("/proc")):
    """Minimum headroom across host and all visible memory cgroup ancestors.

    Include memory.high as a conservative pressure threshold, not only the hard
    memory.max. Do not count swap or assume inaccessible parent limits are free.
    """
    data = {}
    for line in (proc / "meminfo").read_text().splitlines():
        match = re.match(r"(MemTotal|MemAvailable):\s*(\d+)\s+kB$", line)
        if match:
            data[match[1]] = int(match[2]) * 1024
    if set(data) != {"MemTotal", "MemAvailable"} or not 0 <= data["MemAvailable"] <= data["MemTotal"]:
        raise ValueError("Host memory availability is unknown")
    scopes = [{"kind": "host", "capacity_bytes": data["MemTotal"], "available_bytes": data["MemAvailable"]}]
    members = {}
    for line in (proc / "self/cgroup").read_text().splitlines():
        _, controllers, path = line.split(":", 2)
        members[controllers] = PurePosixPath(path)
    found = False
    for line in (proc / "self/mountinfo").read_text().splitlines():
        before, after = line.split(" - ", 1)
        fields, filesystem = before.split(), after.split()
        kind = filesystem[0]
        if kind == "cgroup2" and "" in members:
            member, names = members[""], ("memory.max", "memory.high", "memory.current")
        elif kind == "cgroup" and "memory" in filesystem[2].split(","):
            member = next((p for controllers, p in members.items() if "memory" in controllers.split(",")), None)
            names = ("memory.limit_in_bytes", "memory.soft_limit_in_bytes", "memory.usage_in_bytes")
            if member is None:
                raise ValueError("Memory cgroup membership is unknown")
        else:
            continue
        found = True
        root, mount = PurePosixPath(_unescape(fields[3])), Path(_unescape(fields[4]))
        if ".." in member.parts:
            raise ValueError("Memory cgroup is outside the visible hierarchy")
        # A cgroup namespace commonly reports '/' while its mount root names
        # the host's container path. Otherwise map membership into that mount.
        relative = PurePosixPath(".") if member == PurePosixPath("/") else member.relative_to(root)
        current = mount.joinpath(*relative.parts)
        while True:
            limits = []
            for name in names[:2]:
                path = current / name
                if path.exists():
                    value = path.read_text().strip()
                    if value != "max":
                        limit = int(value)
                        if limit < 0:
                            raise ValueError("Invalid memory cgroup limit")
                        # v1 uses huge values for unlimited; soft limit zero
                        # means unset. A v2 zero hard limit is real.
                        if kind == "cgroup" and (limit == 0 or limit >= data["MemTotal"]):
                            continue
                        limits.append(limit)
            if limits:
                used = int((current / names[2]).read_text().strip())
                if used < 0:
                    raise ValueError("Invalid memory cgroup usage")
                limit = min(limits)
                scopes.append({"kind": kind, "capacity_bytes": limit, "available_bytes": max(0, limit - used)})
            elif current != mount and not (current / names[2]).exists():
                raise ValueError("Memory cgroup usage is inaccessible")
            if current == mount:
                break
            current = current.parent
    if not found and any(not controllers or "memory" in controllers.split(",") for controllers in members):
        raise ValueError("Memory cgroup mount is inaccessible")
    return {"measured_at": time.time(), "capacity_bytes": min(s["capacity_bytes"] for s in scopes),
            "available_bytes": min(s["available_bytes"] for s in scopes), "scopes": scopes, "device": "cpu"}


class AllocationDenied(ValueError):
    def __init__(self, decision):
        self.decision = decision
        super().__init__(decision["reason"])


class MemoryGuard:
    def __init__(self, policy=None, probe=memory_snapshot, lock_path=None):
        self.policy, self.probe = policy or MemoryPolicy.from_env(), probe
        self.lock_path = Path(lock_path or Path(tempfile.gettempdir()) / "agent-harness-tensor-memory.lock")
        self._local = threading.local()

    def assess(self, estimate):
        out = {"object": "TensorAllocationDecisionV1", "policy": asdict(self.policy),
               "estimated_peak_bytes": estimate, "verdict": "unsafe", "advisory_only": True}
        try:
            snapshot = self.probe()
            available, capacity = snapshot["available_bytes"], snapshot["capacity_bytes"]
            if not isinstance(available, int) or not isinstance(capacity, int) or not 0 <= available <= capacity:
                raise ValueError("Resource probe returned invalid headroom")
            floor = max(self.policy.floor_bytes, math.ceil(capacity * self.policy.floor_fraction))
            out |= {"resources": snapshot, "floor_bytes": floor,
                    "available_after_estimate_bytes": available - estimate}
            if estimate < 0 or estimate > self.policy.max_allocation_bytes:
                out["reason"] = "Calculation exceeds the operator allocation cap; use a smaller view"
            elif available - estimate < floor:
                out["reason"] = "Calculation would breach the configured memory reserve"
            else:
                out |= {"verdict": "safe", "reason": "Estimate fits current headroom above the reserve"}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            out["reason"] = f"Resource availability is unknown: {type(exc).__name__}"
        return out

    @contextmanager
    def reserve(self, estimate):
        # A prompt cannot bypass this lock. It covers different backend instances
        # and processes in this container. A request that finds it held waits (`wait_seconds`) for the holder.
        global _HOLDER
        me = threading.get_ident()
        if _HOLDER == me or not _LOCK.acquire(timeout=self.policy.wait_seconds):
            raise AllocationDenied({"verdict": "unsafe", "reason": "Another tensor calculation holds the memory reservation"})
        _HOLDER = me
        handle = None
        try:
            try:
                import fcntl
                handle = self.lock_path.open("a")
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (OSError, ImportError):
                raise AllocationDenied({"verdict": "unsafe", "reason": "Tensor allocation reservation is unavailable or busy"}) from None
            decision = self.assess(estimate)
            if decision["verdict"] != "safe":
                raise AllocationDenied(decision)
            self._local.estimate = estimate
            receipt = {**decision, "advisory_only": False}
            yield receipt
            receipt["resources_after"] = self.checkpoint(remaining=0)["resources"]
        finally:
            self._local.estimate = None
            if handle is not None:
                handle.close()
            _HOLDER = None
            _LOCK.release()

    def checkpoint(self, remaining=None):
        estimate = getattr(self._local, "estimate", None)
        if estimate is None:
            raise AllocationDenied({"verdict": "unsafe", "reason": "Tensor payload access requires an active allocation reservation"})
        decision = self.assess(estimate if remaining is None else remaining)
        if decision["verdict"] != "safe":
            raise AllocationDenied(decision)
        return decision

    def require(self, estimate):
        reserved = getattr(self._local, "estimate", None)
        if reserved is None:
            self.checkpoint()
        if estimate > reserved:
            raise AllocationDenied({"verdict": "unsafe", "reason": "Actual tensor projection exceeds its allocation reservation; replan"})
        self.checkpoint()
