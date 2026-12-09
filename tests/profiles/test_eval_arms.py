"""Eval arms: `arms` in a deployment entry installs eval-only sibling agents with the live agent's record.

In-memory stores and scripted models: no model endpoint is called.
"""

import json
from dataclasses import replace

import pytest

pytest.importorskip("deepagents")

from langgraph.store.memory import InMemoryStore  # noqa: E402
from test_platform_profiles import HAIKU_ENV, OMNI, run  # noqa: E402

from agent_harness.agents import AgentRegistry, Routes  # noqa: E402
from agent_harness.agents.profiles import (  # noqa: E402
    PROFILE_DIGEST, _content_digest, definitions, install_profiles, record_hash,
)
from agent_harness.context import FLEET  # noqa: E402

SUPER = "nemotron-3-super"
ARMS = {"resume-ask": {"haiku": {"route": "haiku"}, "super": {"model": SUPER}}}
RESUME = {"tenant": "resume-test", "profiles": ["resume"], "routes": {"resume-ask": "haiku"}, "arms": ARMS}
PLAIN = {key: value for key, value in RESUME.items() if key != "arms"}
IDS = ("resume-ask", "resume-ask-eval-haiku", "resume-ask-eval-super")
ARM_FIELDS = ("agent_id", "model", "route", "description", "version", "created_by")


def install(store, deployments=None, **kwargs):
    return install_profiles(store, deployments or [RESUME], cards=FLEET, routes=Routes.from_env(HAIKU_ENV), **kwargs)


def stored(store, agent_id=None):
    registry = AgentRegistry(store)
    return registry.get(agent_id) if agent_id else [registry.get(a) for a in IDS]


def sans_arm(agent):
    """A record without what an arm changes and the installer keeps."""
    value = agent.as_record()
    for key in ARM_FIELDS:
        value.pop(key)
    for key in ("eval_of", "eval_arm", PROFILE_DIGEST):
        value["metadata"].pop(key, None)
    return value


def test_arms_install_as_siblings_with_the_live_agents_record_but_for_the_model_or_route():
    store = InMemoryStore()
    report = install(store)
    assert report["installed"] == {a: f"{a}@1" for a in IDS} and report["drift"] == [] and report["unchanged"] == []
    live, haiku, super_ = stored(store)
    assert (live.model, live.route) == (None, "haiku")                       # the live agent keeps its route
    assert (haiku.model, haiku.route) == (None, "haiku")
    assert (super_.model, super_.route) == (SUPER, None)                     # the fleet card, and no route
    assert "eval_of" not in live.metadata and "eval_arm" not in live.metadata
    for sibling, arm in ((haiku, "haiku"), (super_, "super")):
        assert sibling.metadata["eval_of"] == "resume-ask" and sibling.metadata["eval_arm"] == arm
        assert sibling.description.startswith(f"Eval-only arm {arm} of resume-ask")
        assert sibling.kind == live.kind and sibling.instructions == live.instructions
        assert sibling_equal(sibling, live)
        assert sibling.metadata[PROFILE_DIGEST] == _content_digest(sibling)  # each is the installer's own record
    assert sibling_equal(haiku, super_)
    assert live.instructions and live.memory == ("project", "library") and live.metadata["retrieve_first"]


def sibling_equal(sibling, live):
    """Every field but the arm's own is the live agent's, the eval hash included."""
    return sans_arm(sibling) == sans_arm(live)


def test_the_agent_and_its_arms_share_one_record_hash_that_the_stored_records_reproduce():
    store = InMemoryStore()
    install(store)
    live, haiku, super_ = stored(store)
    assert record_hash(haiku) == record_hash(super_) == record_hash(live)    # by construction
    stamp = live.metadata["eval_record_hash"]
    assert len(stamp) == 64 and haiku.metadata["eval_record_hash"] == super_.metadata["eval_record_hash"] == stamp
    assert all(record_hash(agent) == stamp for agent in (live, haiku, super_))


def test_the_record_hash_follows_the_record_and_leaves_out_what_an_arm_changes():
    (live,) = definitions(["resume"], tenant="resume-test")
    base = record_hash(live)
    for same in (replace(live, agent_id="other", model=SUPER, description="Another text.", version=9, created_by="x"),
                 replace(live, model=None, route="haiku"),
                 replace(live, metadata={**live.metadata, "eval_of": "x", "eval_arm": "y", "eval_record_hash": "z",
                                         PROFILE_DIGEST: "d"})):
        assert record_hash(same) == base
    for different in (replace(live, instructions=live.instructions + " More."), replace(live, tools=("a.b",)),
                      replace(live, memory=("project",)), replace(live, kind="team", members=("x@1",)),
                      replace(live, skills=({"id": "x", "name": "x", "description": "x"},)),
                      replace(live, middleware={"model_call_limit": {"run_limit": 3}}),
                      replace(live, metadata={**live.metadata, "retrieve_first": ["/library/resume/"]}),
                      replace(live, metadata={**live.metadata, "memory_tenant": "resume-other"})):
        assert record_hash(different) != base


def test_an_arm_may_set_a_model_or_a_route_whatever_the_live_agent_runs_on():
    store = InMemoryStore()
    on_model = {"tenant": "resume-test", "profiles": ["resume"], "arms": {"resume-ask": {"haiku": {"route": "haiku"}}}}
    install(store, [on_model])
    live, arm = stored(store, "resume-ask"), stored(store, "resume-ask-eval-haiku")
    assert (live.model, live.route) == (OMNI, None) and (arm.model, arm.route) == (None, "haiku")
    assert record_hash(live) == record_hash(arm) == arm.metadata["eval_record_hash"]


def test_reinstalling_changes_nothing():
    store = InMemoryStore()
    install(store)
    again = install(store)
    assert again["installed"] == {} and sorted(again["unchanged"]) == sorted(IDS) and again["drift"] == []
    assert again["seeded"] == []
    registry = AgentRegistry(store)
    assert all(registry.versions(a) == [1] for a in IDS)
    assert set(again["expected_digests"]) == set(IDS)


def test_a_changed_profile_moves_the_agent_and_its_arms_to_one_new_hash(monkeypatch):
    from agent_harness.agents import profiles

    store = InMemoryStore()
    install(store)
    before = stored(store, "resume-ask").metadata["eval_record_hash"]
    packaged = profiles.read_asset
    monkeypatch.setattr(profiles, "read_asset", lambda path: (
        "Revised prompt." if path == "prompts/resume-ask.md" else packaged(path)))
    report = install(store)
    assert report["installed"] == {a: f"{a}@2" for a in IDS} and report["drift"] == []
    live, haiku, super_ = stored(store)
    assert live.instructions.endswith("Revised prompt.") and super_.instructions == live.instructions
    assert live.metadata["eval_record_hash"] != before
    assert record_hash(live) == haiku.metadata["eval_record_hash"] == super_.metadata["eval_record_hash"]


def test_an_entry_without_arms_installs_as_it_did_and_arms_come_and_go_without_drift():
    store = InMemoryStore()
    assert definitions(["resume"], tenant="resume-test", arms=None) == definitions(["resume"], tenant="resume-test")
    first = install(store, [PLAIN])
    assert first["installed"] == {"resume-ask": "resume-ask@1"}
    assert "eval_record_hash" not in stored(store, "resume-ask").metadata
    assert "eval_of" not in stored(store, "resume-ask").metadata
    assert install(store, [PLAIN])["installed"] == {}
    added = install(store)                                   # arms added later: the live record takes the hash
    assert added["installed"] == {"resume-ask": "resume-ask@2", "resume-ask-eval-haiku": "resume-ask-eval-haiku@1",
                                  "resume-ask-eval-super": "resume-ask-eval-super@1"} and added["drift"] == []
    assert stored(store, "resume-ask").metadata["eval_record_hash"] == record_hash(stored(store, "resume-ask"))
    removed = install(store, [PLAIN])                        # arms removed: the live record drops it; siblings stay
    assert removed["installed"] == {"resume-ask": "resume-ask@3"} and removed["drift"] == []
    assert "eval_record_hash" not in stored(store, "resume-ask").metadata
    assert AgentRegistry(store).versions("resume-ask-eval-haiku") == [1]


def test_a_live_record_someone_edited_is_drift_as_ever_and_its_stored_hash_no_longer_matches_its_record():
    store = InMemoryStore()
    install(store)
    registry = AgentRegistry(store)
    registry.save(replace(registry.get("resume-ask"), instructions="An edited prompt."))
    report = install(store)
    assert [d["agent_id"] for d in report["drift"]] == ["resume-ask"] and report["installed"] == {}
    live, haiku = stored(store, "resume-ask"), stored(store, "resume-ask-eval-haiku")
    assert record_hash(live) != haiku.metadata["eval_record_hash"]       # a runner that recomputes it sees the edit
    adopted = install(store, adopt={"resume-ask"})
    assert adopted["adopted"] == ["resume-ask"] and adopted["installed"] == {"resume-ask": "resume-ask@3"}
    assert record_hash(stored(store, "resume-ask")) == haiku.metadata["eval_record_hash"]
    assert install(store)["installed"] == {}


def test_a_team_arm_names_the_live_teams_members_and_settles_with_them():
    models = {"front": OMNI, "lead": OMNI, "worker": OMNI, "omni": OMNI}
    deployment = {"tenant": "estate-test", "profiles": ["core"], "models": models,
                  "arms": {"lead": {"super": {"model": SUPER}}}}
    store = InMemoryStore()
    registry = AgentRegistry(store)
    install_profiles(store, [deployment], cards=FLEET)
    lead, arm = registry.get("lead"), registry.get("lead-eval-super")
    assert lead.members == arm.members == ("worker@1", "omni@1") and arm.model == SUPER
    assert record_hash(arm) == record_hash(lead) == lead.metadata["eval_record_hash"]
    assert install_profiles(store, [deployment], cards=FLEET)["installed"] == {}
    moved = install_profiles(store, [{**deployment, "models": {**models, "worker": SUPER}}], cards=FLEET)
    assert moved["installed"] == {"front": "front@2", "lead": "lead@2", "lead-eval-super": "lead-eval-super@2",
                                  "worker": "worker@2"}
    lead, arm = registry.get("lead"), registry.get("lead-eval-super")
    assert lead.members == arm.members == ("worker@2", "omni@1")
    assert arm.metadata["eval_record_hash"] == lead.metadata["eval_record_hash"] == record_hash(lead)


def test_a_sibling_gets_the_seeds_the_live_agent_has_under_its_own_agent_memory():
    store = InMemoryStore()
    deployment = {"tenant": "estate-test", "profiles": ["core"], "arms": {"lead": {"super": {"model": SUPER}}}}
    report = install_profiles(store, [deployment], cards=FLEET)
    live = store.get(("estate-test", "agent", "lead"), "/AGENTS.md")
    arm = store.get(("estate-test", "agent", "lead-eval-super"), "/AGENTS.md")
    assert live is not None and arm is not None and live.value["content"] == arm.value["content"]
    assert live.value["seed_sha256"] == arm.value["seed_sha256"]
    seeded = [(tuple(s["namespace"]), s["key"]) for s in report["seeded"]]
    assert (("estate-test", "agent", "lead-eval-super"), "/AGENTS.md") in seeded
    assert len(seeded) == len(set(seeded))                                    # the group's own seeds are written once
    again = install_profiles(store, [deployment], cards=FLEET, update=True)
    assert again["seeded"] == [] and again["refreshed"] == [] and again["stale"] == []


def test_a_sibling_on_the_live_agents_own_model_answers_from_the_same_prompt_and_memory():
    store = InMemoryStore()
    deployment = {"tenant": "resume-test", "profiles": ["resume"], "arms": {"resume-ask": {"same": {"model": OMNI}}}}
    install(store, [deployment])
    prompts = [run(store, agent, "resume-test", "resume/visitor-1")[0].prompts[0]
               for agent in ("resume-ask", "resume-ask-eval-same")]
    assert prompts[0] == prompts[1] and "Leo Coleman is an applied AI engineer" in prompts[0]


def test_arms_of_a_group_deployed_to_two_tenants_are_bound_to_both_and_must_agree():
    lab = {"tenant": "resume-lab", "profiles": ["resume"], "arms": {"resume-ask": {"super": {"model": SUPER}}}}
    prod = {**lab, "tenant": "resume-prod"}
    store = InMemoryStore()
    install_profiles(store, [lab, prod], cards=FLEET)
    live, arm = stored(store, "resume-ask"), stored(store, "resume-ask-eval-super")
    assert live.metadata["memory_tenants"] == arm.metadata["memory_tenants"] == ["resume-lab", "resume-prod"]
    assert record_hash(arm) == record_hash(live) == arm.metadata["eval_record_hash"]
    for deployments in ([lab, {**prod, "arms": None}], [{**lab, "arms": None}, prod]):
        refused = InMemoryStore()
        with pytest.raises(ValueError, match="every deployment of a profile group sets the same arms"):
            install_profiles(refused, deployments, cards=FLEET)
        assert refused.search((), limit=1000) == []
    other = {**prod, "arms": {"resume-ask": {"super": {"model": "nemotron-3.5-lightning"}}}}
    with pytest.raises(ValueError, match="resume-ask-eval-super differs between tenants"):
        install_profiles(InMemoryStore(), [lab, other], cards=FLEET)


def arms_of(arms, **more):
    return [{**RESUME, "arms": arms, **more}]


@pytest.mark.parametrize("deployments, message", [
    (arms_of({"other-agent": {"x": {"model": SUPER}}}), "arms must name an agent in the selected groups"),
    (arms_of({"resume-ask": {"x": {"model": SUPER, "route": "haiku"}}}), "exactly one of model or route"),
    (arms_of({"resume-ask": {"x": {}}}), "exactly one of model or route"),
    (arms_of({"resume-ask": {"x": {"model": SUPER, "effort": "low"}}}), "exactly one of model or route"),
    (arms_of({"resume-ask": {"x": {"effort": "low"}}}), "exactly one of model or route"),
    (arms_of({"resume-ask": {"x": SUPER}}), "exactly one of model or route"),
    *[(arms_of({"resume-ask": {name: {"model": SUPER}}}), "arm is named in lowercase letters, digits and dashes")
      for name in ("Haiku", "-x", "has space", "x_y", "x.y", "")],
    (arms_of({"resume-ask": {"x" * 60: {"model": SUPER}}}), "not a free agent id"),
    (arms_of(["resume-ask"]), "arms is a mapping"),
    (arms_of({"resume-ask": {}}), "at least one arm"),
    (arms_of({"resume-ask": ["x"]}), "at least one arm"),
    (arms_of({"resume-ask": {"x": {"model": ""}}}), "its model is a served model card's name"),
    (arms_of({"resume-ask": {"x": {"route": "Not A Route"}}}), "its route is named in lowercase letters"),
    (arms_of({"resume-ask": {"x": {"model": "no-such-card"}}}), r"no served cards: \['no-such-card'\]"),
    (arms_of({"resume-ask": {"x": {"route": "nowhere"}}}), "profile routes are not served: .*no route nowhere"),
    (arms_of({"resume-ask": {"x": {"route": "haiku"}}}, models={"resume-ask": OMNI}),
     "named in both models and routes"),                                  # the live agent's own rule still holds
])
def test_invalid_arms_are_refused_before_any_write(deployments, message):
    store = InMemoryStore()
    with pytest.raises(ValueError, match=message):
        install(store, deployments)
    assert store.search((), limit=1000) == []


def test_an_arm_may_not_take_an_agent_id_a_profile_already_has(monkeypatch):
    from agent_harness.agents import profiles

    catalog = profiles.catalog()
    spec = catalog["resume"]["agents"][0]
    catalog["resume"] = {**catalog["resume"], "agents": [spec, {**spec, "agent_id": "resume-ask-eval-x"}]}
    monkeypatch.setattr(profiles, "catalog", lambda: catalog)
    with pytest.raises(ValueError, match="not a free agent id"):
        definitions(["resume"], tenant="resume-test", arms={"resume-ask": {"x": {"model": SUPER}}})


def test_the_environment_installs_the_arms_the_deployment_names():
    from agent_harness.agents.profiles import install_from_env

    env = {**HAIKU_ENV, "HARNESS_AGENT_PROFILES": json.dumps([RESUME])}
    store = InMemoryStore()
    report = install_from_env(store, env, cards=FLEET)
    assert set(report["installed"]) == set(IDS)
    assert stored(store, "resume-ask-eval-super").model == SUPER
    assert install_from_env(store, env, cards=FLEET)["installed"] == {}


# ---- arms that vary the retrieve-first ranker ----

RANKER_ARMS = {"resume-ask": {"rerank": {"ranker": "rerank"}, "euler": {"ranker": "euler_frenet"},
                              "super-euler": {"model": SUPER, "ranker": "euler_frenet"},
                              "haiku-cosine": {"route": "haiku", "ranker": "cosine"}}}
RANKERS = {**RESUME, "arms": RANKER_ARMS}
RANKER_IDS = ("resume-ask", *(f"resume-ask-eval-{arm}" for arm in RANKER_ARMS["resume-ask"]))


def test_an_arm_may_set_a_ranker_alone_and_the_sibling_keeps_the_live_agents_model_or_route():
    store = InMemoryStore()
    report = install(store, [RANKERS])
    assert report["installed"] == {a: f"{a}@1" for a in RANKER_IDS} and report["drift"] == []
    live, rerank, euler, mixed, cosine = (stored(store, a) for a in RANKER_IDS)
    assert (live.model, live.route) == (None, "haiku") and "retrieve_first_ranker" not in live.metadata
    for arm, ranker in ((rerank, "rerank"), (euler, "euler_frenet")):
        assert (arm.model, arm.route) == (None, "haiku")                       # the live agent's route, kept
        assert arm.metadata["retrieve_first_ranker"] == ranker
        assert arm.metadata["eval_of"] == "resume-ask" and arm.metadata["eval_arm"] == arm.agent_id.removeprefix("resume-ask-eval-")
        assert arm.description.startswith("Eval-only arm") and "different ranker" in arm.description
        assert arm.instructions == live.instructions and arm.metadata["retrieve_first"] == live.metadata["retrieve_first"]
    assert (mixed.model, mixed.route, mixed.metadata["retrieve_first_ranker"]) == (SUPER, None, "euler_frenet")
    assert (cosine.model, cosine.route, cosine.metadata["retrieve_first_ranker"]) == (None, "haiku", "cosine")
    assert "different model and ranker" in mixed.description and "different route and ranker" in cosine.description


def test_a_ranker_alone_on_an_agent_that_runs_on_a_model_keeps_the_model():
    store = InMemoryStore()
    install(store, [{"tenant": "resume-test", "profiles": ["resume"], "arms": {"resume-ask": {"euler": {"ranker": "euler_frenet"}}}}])
    live, arm = stored(store, "resume-ask"), stored(store, "resume-ask-eval-euler")
    assert (live.model, live.route) == (OMNI, None) and (arm.model, arm.route) == (OMNI, None)
    assert record_hash(live) == record_hash(arm) == arm.metadata["eval_record_hash"]


def test_every_ranker_arm_shares_the_live_agents_record_hash_and_the_ranker_is_left_out_of_it():
    store = InMemoryStore()
    install(store, [RANKERS])
    records = [stored(store, a) for a in RANKER_IDS]
    stamp = records[0].metadata["eval_record_hash"]
    assert {record_hash(r) for r in records} == {stamp} == {r.metadata["eval_record_hash"] for r in records}
    live, rerank = records[0], records[1]
    assert sans_arm(rerank)["metadata"] == {**sans_arm(live)["metadata"], "retrieve_first_ranker": "rerank"}   # the one thing that differs
    assert {**sans_arm(rerank), "metadata": None} == {**sans_arm(live), "metadata": None}
    (live,) = definitions(["resume"], tenant="resume-test")
    base = record_hash(live)
    for same in ("rerank", "euler_frenet", "cosine"):
        assert record_hash(replace(live, metadata={**live.metadata, "retrieve_first_ranker": same})) == base
    assert record_hash(replace(live, metadata={**live.metadata, "retrieve_first": ["/library/resume/"]})) != base
    assert install(store, [RANKERS])["installed"] == {}                      # nothing to change a second time


def test_a_deployment_may_give_the_live_agent_a_ranker_and_an_arm_may_set_another_or_none_at_all():
    store = InMemoryStore()
    deployment = {**RANKERS, "arms": {"resume-ask": {"cosine": {"ranker": "cosine"}, "haiku": {"route": "haiku"}}},
                  "rankers": {"resume-ask": "euler_frenet"}}
    install(store, [deployment])
    live, cosine, haiku = stored(store, "resume-ask"), stored(store, "resume-ask-eval-cosine"), stored(store, "resume-ask-eval-haiku")
    assert live.metadata["retrieve_first_ranker"] == "euler_frenet"
    assert cosine.metadata["retrieve_first_ranker"] == "cosine"              # the arm that stands for today's retrieval
    assert haiku.metadata["retrieve_first_ranker"] == "euler_frenet"         # an arm that sets none is the live agent's
    assert record_hash(live) == record_hash(cosine) == record_hash(haiku) == live.metadata["eval_record_hash"]
    assert install(store, [deployment])["installed"] == {}
    (plain,) = definitions(["resume"], tenant="resume-test", rankers=None)
    assert "retrieve_first_ranker" not in plain.metadata                     # an agent without one is as it was


def test_the_environment_installs_the_rankers_a_deployment_names():
    from agent_harness.agents.profiles import install_from_env

    env = {**HAIKU_ENV, "HARNESS_AGENT_PROFILES": json.dumps([{**RANKERS, "rankers": {"resume-ask": "rerank"}}])}
    store = InMemoryStore()
    report = install_from_env(store, env, cards=FLEET)
    assert set(report["installed"]) == set(RANKER_IDS)
    assert stored(store, "resume-ask").metadata["retrieve_first_ranker"] == "rerank"
    assert stored(store, "resume-ask-eval-euler").metadata["retrieve_first_ranker"] == "euler_frenet"
    assert install_from_env(store, env, cards=FLEET)["installed"] == {}


def test_a_group_deployed_to_two_tenants_has_one_ranker():
    lab = {"tenant": "resume-lab", "profiles": ["resume"], "rankers": {"resume-ask": "rerank"}}
    prod = {**lab, "tenant": "resume-prod"}
    store = InMemoryStore()
    install_profiles(store, [lab, prod], cards=FLEET)
    assert stored(store, "resume-ask").metadata["memory_tenants"] == ["resume-lab", "resume-prod"]
    with pytest.raises(ValueError, match="resume-ask differs between tenants"):
        install_profiles(InMemoryStore(), [lab, {**prod, "rankers": {"resume-ask": "euler_frenet"}}], cards=FLEET)


@pytest.mark.parametrize("deployments, message", [
    (arms_of({"resume-ask": {"x": {"ranker": "bm25"}}}), "its ranker is one of cosine, rerank, euler_frenet"),
    (arms_of({"resume-ask": {"x": {"ranker": None}}}), "its ranker is one of"),
    (arms_of({"resume-ask": {"x": {"ranker": ""}}}), "its ranker is one of"),
    (arms_of({"resume-ask": {"x": {"model": SUPER, "route": "haiku", "ranker": "rerank"}}}), "exactly one of model or route"),
    (arms_of({"resume-ask": {"x": {"ranker": "rerank", "effort": "low"}}}), "exactly one of model or route"),
    (arms_of({"resume-ask": {"x": {"model": "no-such-card", "ranker": "rerank"}}}), r"no served cards: \['no-such-card'\]"),
    (arms_of({"resume-ask": {"x": {"route": "nowhere", "ranker": "rerank"}}}), "profile routes are not served"),
    ([{**RESUME, "rankers": {"resume-ask": "bm25"}}], "resume-ask: 'bm25' is not a ranker"),
    ([{**RESUME, "rankers": {"other-agent": "rerank"}}], "rankers must name an agent in the selected groups"),
    ([{**RESUME, "rankers": ["rerank"]}], "rankers is a mapping"),
    ([{**RESUME, "ranker": "rerank"}], "a deployment sets tenant, profiles, and optionally"),
])
def test_invalid_rankers_are_refused_before_any_write(deployments, message):
    store = InMemoryStore()
    with pytest.raises(ValueError, match=message):
        install(store, deployments)
    assert store.search((), limit=1000) == []


def test_a_ranker_is_for_an_agent_that_retrieves_first():
    store = InMemoryStore()
    models = {"front": OMNI, "lead": OMNI, "worker": OMNI, "omni": OMNI}
    for deployment, message in (({"tenant": "estate-test", "profiles": ["core"], "models": models,
                                  "arms": {"lead": {"x": {"ranker": "rerank"}}}}, "lead arm 'x': a ranker is for an agent that retrieves first"),
                                ({"tenant": "estate-test", "profiles": ["core"], "models": models,
                                  "rankers": {"lead": "rerank"}}, "lead: a ranker is for an agent that retrieves first")):
        with pytest.raises(ValueError, match=message):
            install_profiles(store, [deployment], cards=FLEET)
    assert store.search((), limit=1000) == []
