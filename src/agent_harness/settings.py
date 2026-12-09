"""The harness's settings for its served agents, read once from the environment.

| Variable | Default | What |
|---|---|---|
| `HARNESS_EMBED_URL` | unset | the embedding model's OpenAI-compatible base URL (`vllm-embed`); unset, nothing is searchable |
| `HARNESS_EMBED_MODEL` | `nemotron-3-embed-1b` | its served name |
| `HARNESS_EMBED_DIMS` | `1024` | its dimensions, asked for on every request (Nemotron-3-Embed's first 1,024 of 2,048) and fixed by the store's first `setup()` |
| `HARNESS_EMBED_QUERY_PREFIX` | the model's: `query: ` for Nemotron-3-Embed, Qwen3-Embedding's instruction, else none | put before every search query |
| `HARNESS_EMBED_PASSAGE_PREFIX` | the model's: `passage: ` for Nemotron-3-Embed, else none | put before every passage the store indexes |
| `HARNESS_RERANK_URL` | unset | the cross-encoder's base URL (vLLM serving `llama-nemotron-rerank-1b-v2`): `POST {url}/rerank`; unset, the `rerank` ranker keeps the cosine order (`retrieval.rankers`) |
| `HARNESS_RERANK_MODEL` | `llama-nemotron-rerank-1b-v2` | its served name |
| `HARNESS_RERANK_TIMEOUT_SECONDS` | `10` | how long a rerank request may take before the cosine order is kept |
| `HARNESS_RANKER_AUTHORITY` | `{}` | a JSON object from a mount (`"/library/resume/"`) to the authority, 0 to 1, the `euler_frenet` ranker gives its passages (default 1) |
| `HARNESS_SANDBOX_POOL` | `harness-python` | the warm pool team sandboxes are claimed from (`harness.sandbox`) |
| `HARNESS_SANDBOX_NAMESPACE` | `harness-sandboxes` | where the pool and its claims are |
| `HARNESS_SANDBOX_ROOT` | `/workspace` | the workspace: sandboxd's `--root-dir` in the sandbox image |
| `HARNESS_SANDBOX_TEAM_SECONDS` | `21600` | a team sandbox's window: its claim lasts the window it started in and one more |
| `HARNESS_SANDBOX_COMMAND_TIMEOUT_SECONDS` | `120` | a command's default timeout |
| `HARNESS_SANDBOX_MAX_OUTPUT_BYTES` | `32768` | a command's output budget |
| `HARNESS_MAX_FILE_BYTES` | `131072` | the largest file an agent writes through its `HarnessBackend` |
| `HARNESS_TENSORSTORE_URL` | unset | the tensor store the `tensors` scope mounts at `/tensors/` (`TensorBackend`): a kvstore URL TensorStore opens, such as `http://tensorstore-lab.ml.svc.cluster.local:8080/zarr/`; unset, nothing is mounted |
| `HARNESS_TENSORSTORE_WRITABLE` | `false` | whether agents may change it (an HTTP store never is) |
| `HARNESS_AXIS_URL` | unset | Axis Learning's internal read API, which the `axis` scope reads through (`backend.axis`) at `/axis/`; unset, nothing is mounted |
| `HARNESS_AXIS_KEY` | unset | the harness's key for it (Axis keeps its SHA-256); without one, nothing is mounted |
"""

import json
import math
import os
from dataclasses import dataclass, field

from agent_harness.backend.claims import NAMESPACE, POOL
from agent_harness.backend.vectors import prefixes


def flag(text):
    """A boolean setting: true, false, 1, 0, yes or no."""
    value = {"true": True, "1": True, "yes": True, "false": False, "0": False, "no": False}.get(text.strip().lower())
    if value is None:
        raise ValueError(text)
    return value


def json_object(text):
    """A JSON object from text (a setting that maps names to values)."""
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError(text)
    return value


@dataclass(frozen=True)
class HarnessSettings:
    embed_url: str | None = None
    embed_model: str = "nemotron-3-embed-1b"
    embed_dims: int = 1024
    query_prefix: str | None = None
    passage_prefix: str | None = None
    rerank_url: str | None = None
    rerank_model: str = "llama-nemotron-rerank-1b-v2"
    rerank_timeout_seconds: int = 10
    ranker_authority: dict = field(default_factory=dict, hash=False)
    sandbox_pool: str = POOL
    sandbox_namespace: str = NAMESPACE
    sandbox_root: str = "/workspace"
    sandbox_team_seconds: int = 6 * 3600
    command_timeout_seconds: int = 120
    max_output_bytes: int = 32768
    max_file_bytes: int = 128 * 1024
    tensorstore_url: str | None = None
    tensorstore_writable: bool = False
    axis_url: str | None = None
    axis_key: str | None = None

    def __post_init__(self):
        for name in ("embed_dims", "rerank_timeout_seconds", "sandbox_team_seconds", "command_timeout_seconds",
                     "max_output_bytes", "max_file_bytes"):
            if not isinstance(getattr(self, name), int) or getattr(self, name) < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not self.sandbox_root.startswith("/") or self.sandbox_root.rstrip("/") == "":
            raise ValueError("sandbox_root is an absolute path other than /")
        authority = self.ranker_authority
        if not isinstance(authority, dict) or any(
                not isinstance(mount, str) or isinstance(value, bool) or not isinstance(value, int | float)
                or not math.isfinite(value) or not 0 <= value <= 1 for mount, value in authority.items()):
            raise ValueError("ranker_authority maps a mount to an authority between 0 and 1")
        object.__setattr__(self, "ranker_authority", dict(authority))
        query, passage = prefixes(self.embed_model)
        if self.query_prefix is None:
            object.__setattr__(self, "query_prefix", query)
        if self.passage_prefix is None:
            object.__setattr__(self, "passage_prefix", passage)

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        given = {}
        for name, variable, kind in (
                ("embed_url", "HARNESS_EMBED_URL", str), ("embed_model", "HARNESS_EMBED_MODEL", str),
                ("embed_dims", "HARNESS_EMBED_DIMS", int), ("query_prefix", "HARNESS_EMBED_QUERY_PREFIX", str),
                ("passage_prefix", "HARNESS_EMBED_PASSAGE_PREFIX", str),
                ("rerank_url", "HARNESS_RERANK_URL", str), ("rerank_model", "HARNESS_RERANK_MODEL", str),
                ("rerank_timeout_seconds", "HARNESS_RERANK_TIMEOUT_SECONDS", int),
                ("ranker_authority", "HARNESS_RANKER_AUTHORITY", json_object),
                ("sandbox_pool", "HARNESS_SANDBOX_POOL", str), ("sandbox_namespace", "HARNESS_SANDBOX_NAMESPACE", str),
                ("sandbox_root", "HARNESS_SANDBOX_ROOT", str),
                ("sandbox_team_seconds", "HARNESS_SANDBOX_TEAM_SECONDS", int),
                ("command_timeout_seconds", "HARNESS_SANDBOX_COMMAND_TIMEOUT_SECONDS", int),
                ("max_output_bytes", "HARNESS_SANDBOX_MAX_OUTPUT_BYTES", int),
                ("max_file_bytes", "HARNESS_MAX_FILE_BYTES", int),
                ("tensorstore_url", "HARNESS_TENSORSTORE_URL", str),
                ("tensorstore_writable", "HARNESS_TENSORSTORE_WRITABLE", flag),
                ("axis_url", "HARNESS_AXIS_URL", str), ("axis_key", "HARNESS_AXIS_KEY", str)):
            if env.get(variable) not in (None, ""):
                try:
                    given[name] = kind(env[variable])
                except ValueError:
                    raise ValueError(f"{variable} must be a {kind.__name__}, not {env[variable]!r}") from None
        return cls(**given)

    def embeddings(self):
        """The fleet's embedding model, or None when no URL is set."""
        if not self.embed_url:
            return None
        from agent_harness.backend.store import fleet_embeddings
        return fleet_embeddings(self.embed_url, self.embed_model, dimensions=self.embed_dims)
