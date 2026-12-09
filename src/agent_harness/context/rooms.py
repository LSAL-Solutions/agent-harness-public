"""Each model server's rooms, for agent-protocol's run queue (`APS_QUEUE`): how many requests it takes at once, and
how many of those are free now. The queue feeds a model as many waiting runs as it has free rooms, in parallel.

- **Its rooms** are vLLM's own `--max-num-seqs`, read from the Deployment that serves the model: the one whose
  container runs it under its served name (`--served-model-name`), through the Kubernetes API with the server's own
  account (read-only, in `HARNESS_LLM_NAMESPACE`, `llm` by default). They are read again every `READ_AGAIN` seconds,
  so the queue follows vLLM's configuration as it is deployed.
- Where the Deployment can't be read (outside a cluster, an account without the Role, a server deployed elsewhere),
  or it doesn't set `--max-num-seqs`, its rooms are what vLLM says its KV cache holds at full length
  (`vllm:cache_config_info`'s `kv_cache_max_concurrency`, at least one), and the log says why.
- **Free** is its rooms less what vLLM is running and holding (`vllm:num_requests_running` and
  `vllm:num_requests_waiting` on its `/metrics`), read at most once a second per model.
"""

import asyncio
import logging
import os
import re
import time

import httpx

log = logging.getLogger(__name__)

NAMESPACE_ENV = "HARNESS_LLM_NAMESPACE"
READ_AGAIN = 300            # seconds before a model's configured rooms are read again
FRESH = 1.0                 # seconds a model's /metrics reading stays fresh
ACCOUNT = "/var/run/secrets/kubernetes.io/serviceaccount"


def served_names(args):
    """The served model names and `--max-num-seqs` a vLLM container's arguments give: `(names, max_num_seqs)`."""
    names, seqs, args = [], None, [str(a) for a in args or ()]
    for i, arg in enumerate(args):
        for flag in ("--served-model-name", "--max-num-seqs"):
            value = None
            if arg.startswith(flag + "="):
                value = arg.split("=", 1)[1]
            elif arg == flag and i + 1 < len(args):
                value = args[i + 1]
            if value is None:
                continue
            if flag == "--served-model-name":
                names += value.split()
            elif value.isdigit():
                seqs = int(value)
    return names, seqs


def metric(text, name, label=None):
    """The sum of a Prometheus metric's samples in `text`, or a label's value on its first sample."""
    total, found = 0.0, False
    for line in text.splitlines():
        if not (line.startswith(name + "{") or line.startswith(name + " ")):
            continue
        if label is not None:
            match = re.search(rf'{label}="([^"]*)"', line)
            return match.group(1) if match else None
        total += float(line.rsplit(" ", 1)[1])
        found = True
    return total if found else None


class Rooms:
    """The rooms of the fleet's model servers. `cards`: the model cards (`context.fleet`), by served name."""

    def __init__(self, cards, env=None, *, transport=None, account=ACCOUNT):
        self.env = os.environ if env is None else env
        self.cards, self.transport, self.account = dict(cards), transport, account
        self.configured, self.read_at = {}, 0.0      # model -> --max-num-seqs, from the Deployments
        self.readings = {}                           # model -> (when, running, waiting, kv concurrency)
        self.lock = asyncio.Lock()

    async def _deployments(self):
        """`{served name: --max-num-seqs}` from the namespace's Deployments, through the Kubernetes API."""
        host, port = self.env.get("KUBERNETES_SERVICE_HOST"), self.env.get("KUBERNETES_SERVICE_PORT", "443")
        if not host or not os.path.exists(f"{self.account}/token"):
            raise LookupError("not in a cluster: no Kubernetes API to read the vLLM Deployments from")
        with open(f"{self.account}/token") as handle:
            token = handle.read().strip()
        namespace = self.env.get(NAMESPACE_ENV) or "llm"
        async with httpx.AsyncClient(base_url=f"https://{host}:{port}", verify=f"{self.account}/ca.crt",
                                     headers={"Authorization": f"Bearer {token}"}, transport=self.transport,
                                     timeout=10) as client:
            found = await client.get(f"/apis/apps/v1/namespaces/{namespace}/deployments")
            found.raise_for_status()
        configured = {}
        for deployment in found.json().get("items") or ():
            for container in ((deployment.get("spec") or {}).get("template") or {}).get("spec", {}).get(
                    "containers") or ():
                names, seqs = served_names([*(container.get("command") or ()), *(container.get("args") or ())])
                for name in names:
                    if seqs is not None:
                        configured[name] = seqs
        return configured

    async def _configured(self, model):
        if time.monotonic() - self.read_at > READ_AGAIN:
            async with self.lock:
                if time.monotonic() - self.read_at > READ_AGAIN:
                    try:
                        self.configured = await self._deployments()
                    except Exception as error:   # the API or the account: the KV cache's word instead
                        log.warning("rooms: the vLLM Deployments weren't read (%s: %s); each model's rooms are "
                                    "what its KV cache holds", type(error).__name__, error)
                        self.configured = {}
                    self.read_at = time.monotonic()
        return self.configured.get(model)

    async def _reading(self, model):
        kept = self.readings.get(model)
        if kept is not None and time.monotonic() - kept[0] < FRESH:
            return kept[1:]
        card = self.cards[model]
        base = card.url.rstrip("/").removesuffix("/v1")
        async with httpx.AsyncClient(transport=self.transport, timeout=5) as client:
            found = await client.get(f"{base}/metrics")
            found.raise_for_status()
        text = found.text
        running = metric(text, "vllm:num_requests_running") or 0.0
        waiting = metric(text, "vllm:num_requests_waiting") or 0.0
        kv = metric(text, "vllm:cache_config_info", "kv_cache_max_concurrency")
        reading = (time.monotonic(), running, waiting, float(kv) if kv not in (None, "None", "") else None)
        self.readings[model] = reading
        return reading[1:]

    async def rooms(self, model):
        """How many more requests `model`'s server takes now: its rooms less what it is running and holding."""
        if model not in self.cards:
            raise LookupError(f"no model card {model!r}")
        running, waiting, kv = await self._reading(model)
        total = await self._configured(model)
        if total is None:
            total = max(1, int(kv)) if kv else 1
        return max(0, int(total - running - waiting))
