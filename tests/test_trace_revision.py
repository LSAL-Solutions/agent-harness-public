"""Every trace names the harness commit that served it: the platform image sets LANGSMITH_REVISION_ID from CI's build
commit (agent-protocol's server image is built on it), and LangSmith records it on each run as `revision_id`."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_platform_image_carries_the_commit_ci_built_it_from():
    dockerfile = (ROOT / "deploy/platform/Dockerfile").read_text()
    workflow = (ROOT / ".github/workflows/platform.yml").read_text()
    assert re.search(r"^ARG REVISION\b", dockerfile, re.M)
    assert re.search(r"^ENV LANGSMITH_REVISION_ID=\$\{REVISION\}$", dockerfile, re.M)
    build = workflow[workflow.index("--local dockerfile=deploy/platform"):]
    assert "--opt build-arg:REVISION=${{ github.sha }}" in build[:build.index("--metadata-file")]


def test_langsmith_records_the_revision_on_each_run(monkeypatch):
    from langsmith.env import _runtime_env

    monkeypatch.setenv("LANGSMITH_REVISION_ID", "2ea4531dca6b")
    _runtime_env.get_langchain_env_var_metadata.cache_clear()
    try:
        assert _runtime_env.get_langchain_env_var_metadata()["revision_id"] == "2ea4531dca6b"
    finally:
        _runtime_env.get_langchain_env_var_metadata.cache_clear()
