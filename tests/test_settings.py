import pytest

from agent_harness.settings import HarnessSettings


def test_settings_come_from_the_environment_and_are_checked():
    assert HarnessSettings().embed_url is None and HarnessSettings().embeddings() is None
    settings = HarnessSettings.from_env({"HARNESS_EMBED_URL": "http://vllm-embed.llm.svc.cluster.local:8604/v1",
                                         "HARNESS_SANDBOX_TEAM_SECONDS": "900", "HARNESS_MAX_FILE_BYTES": "2048"})
    assert settings.sandbox_team_seconds == 900 and settings.max_file_bytes == 2048
    assert settings.embed_model == "nemotron-3-embed-1b" and settings.embed_dims == 1024
    assert (settings.query_prefix, settings.passage_prefix) == ("query: ", "passage: ")
    assert settings.embeddings().dimensions == 1024
    qwen = HarnessSettings.from_env({"HARNESS_EMBED_MODEL": "qwen3-embedding-0.6b"})
    assert qwen.query_prefix.startswith("Instruct:") and qwen.passage_prefix == ""
    other = HarnessSettings.from_env({"HARNESS_EMBED_MODEL": "bge-m3"})
    assert (other.query_prefix, other.passage_prefix) == ("", "")
    given = HarnessSettings.from_env({"HARNESS_EMBED_QUERY_PREFIX": "q> ", "HARNESS_EMBED_PASSAGE_PREFIX": "doc: "})
    assert (given.query_prefix, given.passage_prefix) == ("q> ", "doc: ")
    assert HarnessSettings.from_env({"HARNESS_TENSORSTORE_WRITABLE": "yes"}).tensorstore_writable is True
    for bad in ({"HARNESS_EMBED_DIMS": "many"}, {"HARNESS_MAX_FILE_BYTES": "0"}, {"HARNESS_SANDBOX_ROOT": "/"},
                {"HARNESS_TENSORSTORE_WRITABLE": "maybe"}):
        with pytest.raises(ValueError):
            HarnessSettings.from_env(bad)


def test_the_rerank_server_and_the_mounts_authority_come_from_the_environment_and_are_checked():
    plain = HarnessSettings()
    assert plain.rerank_url is None and plain.rerank_model == "llama-nemotron-rerank-1b-v2"
    assert plain.rerank_timeout_seconds == 10 and plain.ranker_authority == {}
    given = HarnessSettings.from_env({"HARNESS_RERANK_URL": "http://vllm-rerank.llm.svc.cluster.local:8605/v1",
                                      "HARNESS_RERANK_MODEL": "nvidia/rerank", "HARNESS_RERANK_TIMEOUT_SECONDS": "3",
                                      "HARNESS_RANKER_AUTHORITY": '{"/library/resume/": 1, "/library/resume-docs/": 0.6}'})
    assert given.rerank_url.endswith(":8605/v1") and given.rerank_model == "nvidia/rerank" and given.rerank_timeout_seconds == 3
    assert given.ranker_authority == {"/library/resume/": 1, "/library/resume-docs/": 0.6}
    assert hash(given) == hash(given) and given == HarnessSettings.from_env({
        "HARNESS_RERANK_URL": given.rerank_url, "HARNESS_RERANK_MODEL": "nvidia/rerank", "HARNESS_RERANK_TIMEOUT_SECONDS": "3",
        "HARNESS_RANKER_AUTHORITY": '{"/library/resume/": 1, "/library/resume-docs/": 0.6}'})
    for bad in ({"HARNESS_RERANK_TIMEOUT_SECONDS": "0"}, {"HARNESS_RERANK_TIMEOUT_SECONDS": "slow"},
                {"HARNESS_RANKER_AUTHORITY": "not json"}, {"HARNESS_RANKER_AUTHORITY": "[1]"},
                {"HARNESS_RANKER_AUTHORITY": '{"/library/resume/": 2}'}, {"HARNESS_RANKER_AUTHORITY": '{"/library/resume/": "high"}'},
                {"HARNESS_RANKER_AUTHORITY": '{"/library/resume/": true}'}, {"HARNESS_RANKER_AUTHORITY": '{"/library/resume/": -0.1}'}):
        with pytest.raises(ValueError):
            HarnessSettings.from_env(bad)
    with pytest.raises(ValueError, match="ranker_authority"):
        HarnessSettings(ranker_authority=[("/library/resume/", 1)])
