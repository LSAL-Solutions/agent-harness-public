"""Each model server's rooms for agent-protocol's run queue: vLLM's own --max-num-seqs from the Deployment that serves
it, less what vLLM is running and holding; the KV cache's word where the Deployment can't be read."""

import asyncio

import httpx
import pytest

from agent_harness.context import FLEET
from agent_harness.context.rooms import Rooms, metric, served_names

OMNI, LIGHTNING = "nemotron-3-nano-omni", "nemotron-3.5-lightning"

METRICS = """# HELP vllm:num_requests_running Number of requests in model execution batches.
vllm:num_requests_running{engine="0",model_name="nemotron-3-nano-omni"} 3.0
vllm:num_requests_waiting{engine="0",model_name="nemotron-3-nano-omni"} 1.0
vllm:cache_config_info{block_size="2128",kv_cache_max_concurrency="14.931818181818182",engine="0"} 1.0
"""


def deployment(name, args):
    return {"metadata": {"name": name}, "spec": {"template": {"spec": {"containers": [{"name": "vllm", "args": args}]}}}}


class Cluster:
    """The Kubernetes API's Deployments in `llm`, and each vLLM server's /metrics."""

    def __init__(self, deployments, metrics=METRICS):
        self.deployments, self.metrics, self.seen = deployments, metrics, []

    def __call__(self, request):
        self.seen.append((request.url.host, request.url.path, request.headers.get("authorization")))
        if request.url.path == "/apis/apps/v1/namespaces/llm/deployments":
            if self.deployments is None:
                return httpx.Response(403, json={"reason": "Forbidden"})
            return httpx.Response(200, json={"items": self.deployments})
        if request.url.path == "/metrics":
            return httpx.Response(200, text=self.metrics)
        return httpx.Response(404)


@pytest.fixture
def account(tmp_path):
    (tmp_path / "token").write_text("sa-token\n")
    (tmp_path / "ca.crt").write_text("")
    return tmp_path


def rooms_of(cluster, account, env=None):
    env = {"KUBERNETES_SERVICE_HOST": "10.43.0.1", **(env or {})}
    return Rooms(FLEET, env, transport=httpx.MockTransport(cluster), account=str(account))


def test_a_vllm_containers_served_names_and_max_num_seqs():
    assert served_names(["/hf/hub/omni", f"--served-model-name={OMNI}", "--max-num-seqs=8"]) == ([OMNI], 8)
    assert served_names(["serve", "m", "--served-model-name", "a b", "--max-num-seqs", "10"]) == (["a", "b"], 10)
    assert served_names(["--served-model-name=x"]) == (["x"], None)
    assert metric(METRICS, "vllm:num_requests_running") == 3.0
    assert metric(METRICS, "vllm:cache_config_info", "kv_cache_max_concurrency") == "14.931818181818182"


def test_rooms_are_vllms_max_num_seqs_less_what_it_runs_and_holds(account):
    cluster = Cluster([deployment("vllm-omni", ["/hf/hub/omni", f"--served-model-name={OMNI}", "--max-num-seqs=8"]),
                       deployment("vllm-lightning", [f"--served-model-name={LIGHTNING}", "--max-num-seqs=12"])])
    rooms = rooms_of(cluster, account)
    assert asyncio.run(rooms.rooms(OMNI)) == 8 - 3 - 1
    assert ("10.43.0.1", "/apis/apps/v1/namespaces/llm/deployments", "Bearer sa-token") in cluster.seen
    assert rooms.configured == {OMNI: 8, LIGHTNING: 12}
    cluster.metrics = METRICS.replace("} 3.0", "} 8.0")          # full: running 8, holding 1
    rooms.readings.clear()
    assert asyncio.run(rooms.rooms(OMNI)) == 0
    with pytest.raises(LookupError):
        asyncio.run(rooms.rooms("a-model-with-no-card"))


def test_without_the_deployments_the_kv_cache_says_how_many(account, tmp_path):
    cluster = Cluster(None)                                        # the account may not read them
    assert asyncio.run(rooms_of(cluster, account).rooms(OMNI)) == 14 - 3 - 1
    outside = Rooms(FLEET, {}, transport=httpx.MockTransport(Cluster([])), account=str(tmp_path / "none"))
    assert asyncio.run(outside.rooms(OMNI)) == 14 - 3 - 1        # not in a cluster at all
    cluster = Cluster([deployment("vllm-omni", [f"--served-model-name={OMNI}"])],      # no --max-num-seqs set
                      metrics=METRICS.replace('kv_cache_max_concurrency="14.931818181818182"',
                                              'kv_cache_max_concurrency="None"'))
    assert asyncio.run(rooms_of(cluster, account).rooms(OMNI)) == 0     # one room, and the server holds four
