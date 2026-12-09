"""Claiming a team's sandbox from the harness's warm pool: `TeamSandbox`, the served agents' `harness.sandbox`.

A team shares one sandbox across its runs. The claim is named after the tenant, the team and a window of time, so a
retried claim (`adopt_existing`) attaches to the same sandbox instead of taking a second one, and its
`shutdown_after_seconds` lets the agent-sandbox controller delete it at that time even if the harness is down. Names
and label values are hashes: claim names must be DNS-1123 and label values are capped at 63 characters. The pool and
its template are in quantlay-infra (platform/agent-harness).
"""

import hashlib
import threading
import time

from deepagents.backends.sandbox import BaseSandbox

from agent_harness.backend.sandbox import AgentSandbox

POOL, NAMESPACE, TEAM_LABEL = "harness-python", "harness-sandboxes", "harness.quantlay/team"


def _digest(*parts):
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:24]


def claim_name(*parts):
    return "hx-" + _digest(*parts)


def sandbox_client():
    """The in-cluster client: sandboxd by pod IP, no router."""
    from k8s_agent_sandbox import SandboxClient
    from k8s_agent_sandbox.models import SandboxdInClusterConnectionConfig
    return SandboxClient(connection_config=SandboxdInClusterConnectionConfig(mode="pod-ip"))


def claim_team_sandbox(client, *, tenant_id, team, window, lifetime_seconds, pool=POOL, namespace=NAMESPACE,
                       **options):
    """A team's sandbox for one window of time, named after the tenant, the team and the window."""
    sandbox = client.create_sandbox(pool, namespace, claim_name=claim_name(tenant_id, f"team/{team}", f"{window}"),
                                    adopt_existing=True, shutdown_after_seconds=lifetime_seconds,
                                    labels={TEAM_LABEL: _digest(tenant_id, team)})
    return AgentSandbox(sandbox, **options)


class TeamSandbox(BaseSandbox):
    """The sandbox a team's served agents share (`harness.sandbox`). Every run of the team's agents, a leader's and
    its members', works in one sandbox per tenant, so what one fetches the others can read. It is claimed from the
    warm pool the first time a call needs it, under a name made from the run's tenant, the team and the window of
    `window_seconds` the run started in, so every server process finds the same one. A run keeps that window's
    sandbox to its end (its thread is pinned to it at its first call); the claim lasts its window and one more, then
    the controller deletes it, so a run that starts after that gets a new, empty one."""

    enable_capture_offload = False   # as AgentSandbox: commands go through as the model wrote them

    def __init__(self, team, *, client=None, claim=claim_team_sandbox, clock=time.time, window_seconds=6 * 3600,
                 root="/workspace", pool=POOL, namespace=NAMESPACE, **options):
        """`client`: a k8s-agent-sandbox `SandboxClient` (`sandbox_client()` at the first claim when None); `claim`:
        `claim_team_sandbox`, or a stand-in; `options`: `AgentSandbox`'s (`default_timeout`, `max_output_bytes`)."""
        self.team, self.root, self.window = team, root.rstrip("/"), window_seconds
        self._client, self._claim, self._clock = client, claim, clock
        self._options = {"pool": pool, "namespace": namespace, "root": self.root, **options}
        self._lock = threading.Lock()
        self._sandboxes, self._pins = {}, {}

    @property
    def id(self):
        return f"team-sandbox:{self.team}"

    def current(self):
        """The `AgentSandbox` for the call running now: its tenant's, from the window its thread started in."""
        from langgraph.config import get_config
        from langgraph.runtime import get_runtime

        from agent_harness.backend.namespaces import caller

        tenant = caller(get_runtime())[0]
        thread = (get_config().get("configurable") or {}).get("thread_id")
        now = self._clock()
        current = int(now // self.window)
        with self._lock:
            for pin in [p for p, w in self._pins.items() if w < current - 1]:   # their claims have ended
                del self._pins[pin]
            for key in [k for k in self._sandboxes if k[1] < current - 1]:
                del self._sandboxes[key]
            window = self._pins.setdefault((tenant, thread), current)
            found = self._sandboxes.get((tenant, window))
            if found is None:
                if self._client is None:
                    self._client = sandbox_client()
                found = self._claim(self._client, tenant_id=tenant, team=self.team, window=window,
                                    lifetime_seconds=max(60, int((window + 2) * self.window - now)), **self._options)
                self._sandboxes[(tenant, window)] = found
        return found

    def execute(self, command, *, timeout=None):
        return self.current().execute(command, timeout=timeout)

    def run(self, command, *, timeout=None):
        return self.current().run(command, timeout=timeout)

    def upload_files(self, files):
        return self.current().upload_files(files)

    def upload_stream(self, path, stream, *, timeout=600):
        return self.current().upload_stream(path, stream, timeout=timeout)

    def download_files(self, paths):
        return self.current().download_files(paths)

