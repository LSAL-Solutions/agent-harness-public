# llm — the model arms in the cluster

The two vLLM arms readers chat through (omni = arm A, lightning = arm B) run here as Deployments
instead of Docker containers on the hosts. Owner direction 2026-10-01: "create a LLM namespace …
network rules to allow only private dns and internal kubernetes networks", "bring down the current
ones before deploying new", "private dns zone for the llm ns so other ns can access via the mesh".

| File | What |
|---|---|
| `00-namespace.yaml` | `llm`, tier `models`, Linkerd injection on (`linkerd.io/inject: enabled`) |
| `10-networkpolicy.yaml` | ingress only from pods (10.42/16), services (10.43/16) and the nodes' fabric /30s; egress only to kube-dns and the cluster networks |
| `05-priorityclass.yaml` | `llm-yields` (−100, never preempts): the arm that steps aside when a pod needs its node (Super, for the weekly refit on spark3) |
| `20-services.yaml` | pinned ClusterIPs: `vllm-omni` [internal], `vllm-lightning` [internal], `chat` [internal] (the role alias → arm A), `vllm-super` [internal], `vllm-qwen` [internal], `vllm-embed` [internal], `video-ltx` [internal], `vllm-rerank` [internal] |
| `30-vllm-omni.yaml`, `31-vllm-lightning.yaml` | the arms: RuntimeClass `nvidia`, node-pinned, images by digest, uid 1000, probes on `/health`, requests + a memory limit well above the engine budget. Both on spark1 (0.30 + 0.25; owner 2026-10-05) |
| `32-vllm-super.yaml` | Nemotron-3.5-Super-VL-120B-A12B NVFP4 on spark3 (2026-10-16; answers to `nemotron-3.5-super-vl` and, until the harness moves, `nemotron-3-super`): the vllm-b12x image, the card's Mamba and MTP settings, a fixed KV budget; yields to the weekly refit |
| `33-vllm-qwen.yaml` | NVIDIA's Qwen3.8-27B NVFP4 on spark2 (owner 2026-10-05: the one workload that tolerates spark2's no-workloads taint) |
| `34-vllm-embed.yaml` | Qwen3-Embedding-0.6B on spark1 (0.04, 1 GiB fixed KV): `/v1/embeddings`, 1,024 dimensions, for the agent harness's search by meaning. Not a chat arm |
| `35-video-ltx.yaml`, `video-ltx/` | LTX-2.5 (Lightricks, video with audio) in ComfyUI on spark1 (owner 2026-11-04): image `images/comfyui`, weights read-only from spark1's Hugging Face cache, nothing held between renders (`--cache-none --disable-smart-memory`), 40 Gi reserved, `llm-yields`. UI and API at `[internal]` (`POST /prompt`, `GET /history/<id>`, `GET /view`) |
| `36-vllm-rerank.yaml` | NVIDIA's Llama-Nemotron-Rerank-1B-v2 (cross-encoder, BF16) on spark1 (0.05, 512 MiB fixed KV; owner 2026-12-08): `POST /rerank` (Jina/Cohere-style; `/score` too) for the harness's retrieval A/B. The card's score template is a ConfigMap passed with `--chat-template`; weights are fetched into spark1's hub by hand (command in the file). Not a chat arm |
| `arm.sh`, `switch_endpoints.py` | the runbook (below) |
| `../kube-system/coredns-custom.yaml` | the private zone `[internal]` (owner applies: kube-system) |
| `../../k3s-ha/dns/llm-internal-route.service` | optional: host processes on a node resolve the zone (owner installs on spark2) |

## Names

Inside the cluster every pod resolves `[internal]`, `[internal]`,
`[internal]`, `[internal]`, `[internal]`, `[internal]` and `[internal]` (CoreDNS suffix rewrite onto `*.llm.svc.cluster.local`, `answer auto`), as
well as the plain `[internal]`. The pinned ClusterIPs stay for consumers that
must start without DNS (the chat gateway on spark2 today). Meshed clients in other namespaces get
mTLS to the arms through Linkerd; unmeshed ones (Prometheus, the ops watcher, the host gateway)
still get in as plaintext because the namespace keeps Linkerd's default inbound policy. Switch to
`config.linkerd.io/default-inbound-policy: all-authenticated` once the gateway is a meshed pod.

## Runbook (spark2, as the owner)

```
platform/llm/arm.sh retire lightning     # docker stop + rm on spark3, then flush the page cache
platform/llm/arm.sh deploy lightning     # waits for MemAvailable, applies, waits for Ready, smoke-tests
platform/llm/arm.sh switch lightning     # endpoints.json arm B → [internal]; then restart quantlay-gateway
platform/llm/arm.sh retire omni; platform/llm/arm.sh deploy omni; platform/llm/arm.sh switch omni
platform/llm/arm.sh dns                  # after coredns-custom is applied
```

One arm at a time, outside game windows (Thu 20:15, Sun 13:00–23:30, Mon 20:15 ET). The agent is
refused `docker stop` on the hosts by its permission classifier: the owner runs `retire`.

## Model identity

Every arm runs stock vLLM v0.31.0 (Super with b12x kernels). Omni no longer runs the agent harness's worker,
so `/v1/harness/typed` is gone; the harness reads typed answers from each arm's logprobs
(agent-harness `typed/logprobs.py`).

Both arms name the model by its snapshot path under `/hf/hub/...`, never by hub tag: the tag resolves
through `refs/main` to whatever snapshot was fetched last (omni's pointed at a partial one and
crash-looped on 2026-10-01). Lightning's manifest was pinned the same way after its pod was up, so
the next `arm.sh deploy lightning` re-rolls it once onto the identical files — do it in a quiet window.

## Traps

- **The driver keeps a stopped engine's memory.** After `docker stop`, MemAvailable rose only
  8 GB on spark3; `sync; echo 3 > /proc/sys/vm/drop_caches` returned the rest at once (56 → 112 GB).
  `arm.sh retire` does this; `deploy` gates on MemAvailable (58/60 GB) and never co-hosts with a
  Docker arm. The same holds for a terminated pod (a Recreate roll left 53 GB until a flush gave
  74 GB; the running engine is unaffected). **Fixed 2026-10-05 by `40-page-cache-janitor.yaml`**: one
  privileged pod per node drops caches when MemFree falls under 32 GiB, every 20 s while drops free memory (a
  load), backing off to 2 minutes while they free nothing. Watch MemFree, not MemAvailable: on GB10 the GPU
  cannot use page cache, and a stopped engine's memory shows as neither free nor cached until a drop (spark3:
  21 GiB free, 5 cached, 107 after one drop).
- **Root-owned cache files.** The Docker arms ran as root and left root-owned directories under
  `~/.cache/vllm` and some hub models. The pods run as uid 1000 with their own compile cache
  (`~/.cache/vllm-k3s`), `HF_HOME` on an emptyDir and the hub mounted read-only.
- **Images.** `[internal]` resolves to a host address with nothing on :5000 from the
  nodes' Docker; push through the NodePort `[internal]` (already in their insecure list).
  containerd pulls `[internal]/…@sha256` through k3s's registry mirror config as usual.
- **The injector is `failurePolicy: Fail`.** If all three Linkerd injectors are down, no pod can
  be created in `llm` until the annotation is dropped from the namespace.
- **`--gpu-memory-utilization` floats on unified memory.** The fraction is taken of what CUDA reports
  free at start, and the engine's own accounting of the weights differs between runs: lightning's
  first start computed a KV budget of −7 GiB and died; the retry counted 0.84 GiB for weights and
  handed the whole 0.25 to KV (29 GiB, ~52 GB resident). Both arms therefore pin
  `--kv-cache-memory-bytes` (omni 12 GiB, eight requests at its full 262,144-token window; lightning
  8 GiB), which overrides the fraction and makes the footprint weights + KV + activations every time.
- **The cgroup does not see the engine.** Weights and KV live in driver pages: the vllm container
  shows ~4.6 GiB anonymous memory while the node loses ~30 GB. The memory limit bounds only the
  host-side process; MemAvailable on the node is the real gauge (the console alerts under 40 GB).
- **Memory limits on unified memory.** The limits (64/56 Gi) sit well above the engine budget plus
  the host-side process; a memcg kill mid-load would loop. Raise before raising
  `--gpu-memory-utilization`.
