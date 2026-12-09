"""A platform's calls (`middleware.platforms`): the platform's overlay on every call it makes, a call's text and
rubric when the run names it, and the grader every agent has (`agents.capabilities.Platforms`), on the deployment's
grader card."""

from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")

from langchain.agents import create_agent  # noqa: E402
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from pydantic import Field  # noqa: E402

from agent_harness.agents import AgentBuilder, AgentRegistry, AgentVersion  # noqa: E402
from agent_harness.agents.capabilities import Build, Platforms, Workflows  # noqa: E402
from agent_harness.context import FLEET  # noqa: E402
from agent_harness.middleware.platforms import (  # noqa: E402
    PLATFORMS, THINKING_OFF, PlatformCalls, call_settings, calls, load, platform_of,
)

OMNI, SUPER = "nemotron-3-nano-omni", "nemotron-3-super"
AXIS = "axis-learning"


class Recording(GenericFakeChatModel):
    prompts: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(messages[0].text)
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def caller(acting_for):
    """The user agent-protocol gives a run (`langgraph_auth_user`)."""
    return SimpleNamespace(identity=acting_for, tenant_id="estate-internal", acting_for=acting_for, kind="platform",
                           display_name="", permissions=[], is_authenticated=True)


def run(acting_for, **state):
    model = Recording(messages=iter([AIMessage(content="done")]))
    agent = create_agent(model=model, middleware=[PlatformCalls()], system_prompt="Base.")
    out = agent.invoke({"messages": [{"role": "user", "content": "Write the guide."}], **state},
                       {"configurable": {"langgraph_auth_user": caller(acting_for)} if acting_for else {}})
    return model.prompts[0], out


def test_the_platform_is_the_one_the_run_acts_for():
    def of(acting_for):
        return platform_of(SimpleNamespace(server_info=SimpleNamespace(user=caller(acting_for))))
    assert of("platform:axis-learning") == AXIS and of("axis-learning/visitor-7") == AXIS
    assert of("leo@example.com") is None and of("platform:") is None and of("platform:Bad Name") is None
    assert platform_of(SimpleNamespace(server_info=None)) is None
    assert platform_of(SimpleNamespace(server_info=SimpleNamespace(user={"acting_for": "platform:axis-learning"}))) == AXIS


def test_a_platform_ships_its_overlay_and_calls():
    assert (PLATFORMS / AXIS / "AGENTS.md").is_file() and "guide" in calls(AXIS)
    guide = load(AXIS, "guide")
    assert guide.rubric.startswith("- The answer is only one axis.study-guide/v1 JSON object")
    with pytest.raises(LookupError, match="platform axis-learning has no call 'essay' \\(its calls: check, copy, guide"):
        load(AXIS, "essay")
    with pytest.raises(LookupError, match="not a platform call"):
        load(None, "guide")
    assert calls("nobody") == () and calls("../etc") == ()


def test_every_call_a_platform_makes_carries_its_overlay():
    prompt, out = run("platform:axis-learning")
    assert prompt.startswith("Base.") and "<platform>\nThese calls come from Axis Learning" in prompt
    assert "rubric" not in out
    plain, _ = run("leo@example.com")
    assert plain == "Base."                                          # a person: nothing added
    internal, _ = run("platform:events")
    assert internal == "Base."                                       # a platform with no directory adds nothing


def test_a_call_adds_its_rubric_to_the_run_and_the_prompt():
    prompt, out = run("platform:axis-learning", call="guide")
    rubric = load(AXIS, "guide").rubric
    assert out["rubric"] == rubric and out["call"] == "guide"
    assert prompt.endswith(f"Your answer is graded against this rubric:\n{rubric}\n</platform>")
    _, own = run("platform:axis-learning", call="guide", rubric="The caller's own rubric.")
    assert own["rubric"] == "The caller's own rubric."               # a rubric the run brought stays
    with pytest.raises(LookupError, match="has no call 'essay'"):
        run("platform:axis-learning", call="essay")
    with pytest.raises(LookupError, match="not a platform call"):
        run("leo@example.com", call="guide")                         # a person can't name a platform's call


def build(**record):
    agent = AgentVersion(agent_id="helper", kind="deep-agent", description="Helps.", model=OMNI, **record)
    models = {name: Recording(name=name, messages=iter(())) for name in FLEET}
    return Build(agent, FLEET[OMNI], models[OMNI], cards=FLEET, model_for=lambda card: models[card.name],
                 grader=SUPER), models


def test_every_agent_has_a_grader_on_the_deployments_grader_card():
    found, models = build()
    calls_, grader = Platforms().contribute(found).middleware
    assert (calls_.name, grader.name) == ("PlatformCalls", "TeamGrader") and grader._model is models[SUPER]
    own, _ = build(middleware={"rubric": {"rubric": "Cites a source."}})
    assert [m.name for m in Platforms().contribute(own).middleware] == ["PlatformCalls"]   # the record's grades
    flows, models = build(memory=("workflows",))
    assert [m.name for m in Platforms().contribute(flows).middleware] == ["PlatformCalls"]
    assert Workflows().contribute(flows).middleware[-1]._model is models[SUPER]           # the workflow's, on Super
    knowing, _ = build(tools=("harness.knowledge",))
    assert [m.name for m in Platforms(knowledge_grades=True).contribute(knowing).middleware] == ["PlatformCalls"]
    ungraded = Build(found.agent, FLEET[OMNI], models[OMNI], cards=FLEET, model_for=lambda card: models[card.name])
    assert Platforms().contribute(ungraded).middleware[1]._model is models[OMNI]          # no grader set: its own


def test_the_builder_refuses_a_grader_with_no_model_card():
    with pytest.raises(ValueError, match="the grader ghost has no model card"):
        AgentBuilder(AgentRegistry(None), FLEET, grader="ghost")


class Head:
    """A typed head in miniature: each slot's first choice, sure of it or not."""

    def __init__(self, sure=True):
        self.sure, self.reads = sure, []

    def read_slots(self, messages, slots, frame=None):
        from agent_harness.typed.contract import TypedReadout
        from agent_harness.typed.logprobs import row
        self.reads.append([slot.name for slot in slots])
        top, rest = (-0.01, -6.0) if self.sure else (-0.7, -0.8)
        return TypedReadout({s.name: row(s, [(s.choices[0][1], top), *((t, rest) for _, t in s.choices[1:])])
                             for s in slots}, "receipt-1")


class Busy:
    """A typed head whose server refuses the read."""

    def read_slots(self, messages, slots, frame=None):
        from agent_harness.errors import BackendError
        raise BackendError("logprob read refused (HTTP 409)")


def typed_run(head, acting_for="platform:axis-learning", *, run_async=False, **state):
    """The run's last message, and the model (whose `prompts` say whether it decoded)."""
    import asyncio

    from agent_harness.middleware.platforms import call_contract
    from agent_harness.typed.middleware import TypedResponseMiddleware
    model = Recording(messages=iter([AIMessage(content="decoded")]))
    agent = create_agent(model=model, middleware=[PlatformCalls(), TypedResponseMiddleware(
        head, None, contract_for=call_contract)], system_prompt="Base.")
    given = ({"messages": [{"role": "user", "content": "Her answer: plants need sun."}], **state},
             {"configurable": {"langgraph_auth_user": caller(acting_for)}})
    out = asyncio.run(agent.ainvoke(*given)) if run_async else agent.invoke(*given)
    return out["messages"][-1], model


def test_a_call_can_carry_a_typed_contract_and_its_readout_comes_back_on_the_reply():
    import json
    contract = load(AXIS, "check").typed
    assert contract.contract_id == "axis-learning.check"
    assert [s.name for s in contract.slots] == ["completeness", "understanding", "own_words"]
    head = Head()
    reply, model = typed_run(head, call="check")
    assert head.reads == [["completeness", "understanding", "own_words"]] and model.prompts == []
    assert json.loads(reply.content) == {"completeness": "complete", "understanding": "yes", "own_words": "yes"}
    said = reply.response_metadata["typed_readout"]
    assert said["contract"] == "axis-learning.check" and said["receipt_ref"] == "receipt-1"
    assert {name: cell["state"] for name, cell in said["cells"].items()} == {
        "completeness": "COMMITTED", "understanding": "COMMITTED", "own_words": "COMMITTED"}
    untyped = Head()
    assert typed_run(untyped)[0].content == "decoded" and untyped.reads == []           # no call: no typed read
    assert typed_run(untyped, call="guide")[0].content == "decoded" and untyped.reads == []  # a call, no contract


def test_a_typed_call_is_a_reading_never_a_decode():
    """A typed call's caller reads the cells, so an unsure head or one that can't be read costs the read alone: the
    reply has no text and the model never decodes (an agent's own contract still does: tests/test_typed.py)."""
    for run_async in (False, True):
        unsure, model = typed_run(Head(sure=False), call="check", run_async=run_async)
        said = unsure.response_metadata["typed_readout"]
        assert unsure.content == "" and not unsure.tool_calls and model.prompts == []
        assert "decoded" not in said and said["receipt_ref"] == "receipt-1"
        assert {name: (cell["state"], cell["value"]) for name, cell in said["cells"].items()} == {
            "completeness": ("UNSTABLE", "complete"), "understanding": ("UNSTABLE", "yes"),
            "own_words": ("UNSTABLE", "yes")}
        busy, model = typed_run(Busy(), call="check", run_async=run_async)
        assert busy.content == "" and model.prompts == []
        assert busy.response_metadata["typed_readout"] == {"contract": "axis-learning.check",
                                                           "error": "logprob read refused (HTTP 409)"}


def test_the_guide_call_points_at_its_skill_which_brings_axiss_own_checks_as_a_tool():
    import json

    from agent_harness.backend.skills import SKILLS_DIR
    from agent_harness.tools.guide_check import check_guide_tool
    skill = SKILLS_DIR / "axis-learning" / "al-guide-create"
    assert "/skills/axis-learning/al-guide-create/SKILL.md" in load(AXIS, "guide").text
    assert "include_tools: check_guide" in (skill / "SKILL.md").read_text()
    for doc in ("GUIDE_FORMAT.md", "MAPS.md", "guide.schema.json"):
        assert (skill / "references" / doc).is_file()
    for doc in ("MODELS.md", "ACCOUNTS.md"):  # how Axis's model jobs run and who approves a guide: no help writing one
        assert not (skill / "references" / doc).exists() and doc not in (skill / "SKILL.md").read_text()
    guide = load(AXIS, "guide")
    assert "don't read documents first" in guide.text and len(guide.text) < 600  # Axis's request carries the recipe
    assert len([l for l in guide.rubric.splitlines() if l.startswith("- ")]) == 5  # only what a grader can judge
    assert not (skill / "scripts").exists()                 # the check is the tool, not a script to run
    check = check_guide_tool()
    assert check.metadata["harness"]["effect"] == "read"
    for example in skill.glob("examples/w*.json"):
        assert check.invoke({"guide": json.loads(example.read_text())}) == "No problems.", example.name
    bad = json.loads((skill / "examples" / "w41-regions-of-the-united-states.json").read_text())
    bad["sections"][0]["questions"][0]["parts"][0]["map"] = "mars"
    said = check.invoke({"guide": bad})
    assert said.startswith("- ") and 'uses map "mars"' in said
    slip = json.loads((skill / "examples" / "w41-regions-of-the-united-states.json").read_text())
    slip["sections"][0]["questions"][0]["number"] = 1        # a number where text goes: tidied, as Axis tidies it
    assert check.invoke({"guide": slip}) == "No problems."


def test_the_github_platform_triages_a_backlog_pull_request_before_reviewing_it():
    triage = load("github", "triage")
    assert calls("github") == ("triage",) and triage.rubric is None and triage.typed is None
    assert "merge" in triage.text and "update" in triage.text and "close" in triage.text
    prompt, out = run("platform:github", call="triage")
    assert "<platform>\nThese runs come from GitHub's webhook events" in prompt and prompt.endswith(
        triage.text + "\n</platform>")


def test_every_skill_path_a_platform_or_profile_text_names_exists():
    """A call's text or overlay points the agent at `/skills/...`: a path that isn't there sends it nowhere."""
    import re

    from agent_harness.backend.skills import SKILLS_DIR
    from agent_harness.middleware.platforms import PLATFORMS
    profiles = PLATFORMS.parent / "agent_profiles"
    named, missing = 0, []
    for text_file in [*PLATFORMS.rglob("*.md"), *profiles.rglob("*.md")]:
        for path in re.findall(r"/skills/[A-Za-z0-9_./-]+", text_file.read_text(encoding="utf-8")):
            path = path.rstrip(".")
            library = SKILLS_DIR / path.split("/")[2]
            if library.is_dir() and not any(library.iterdir()):
                continue                       # a vendored library that isn't checked out here
            named += 1
            if not (SKILLS_DIR / path.removeprefix("/skills/")).exists():
                missing.append(f"{text_file.name}: {path}")
    assert named >= 3 and missing == []


def test_a_skills_tools_are_shown_only_to_an_agent_that_loads_its_library_and_has_read_the_skill():
    import json

    from langchain_core.messages import ToolMessage
    from langgraph.store.memory import InMemoryStore

    from agent_harness.agents import AgentBuilder, AgentRegistry, standard
    from agent_harness.agents.capabilities import Contribution, SkillTools
    from agent_harness.agents.profiles import install_profiles
    from agent_harness.backend.skills import SKILLS_DIR
    from agent_harness.context import RunContext
    from agent_harness.tools.skill_tools import libraries_loaded, tools_for

    assert libraries_loaded(["/skills/shared/", "/skills/nvidia/skills/", "/skills/axis-learning/"]) == {
        "shared", "nvidia", "axis-learning"}
    assert set(tools_for(["/skills/axis-learning/"])) == {"check_guide"} and tools_for(["/skills/shared/"]) == {}
    store = InMemoryStore()
    install_profiles(store, [{"tenant": "axis-test", "profiles": ["axis-learning"]}], cards=FLEET)
    registry = AgentRegistry(store)
    omni, lightning = registry.get("axis-omni"), registry.get("axis-lightning")
    assert "/skills/axis-learning/" in omni.skill_sources and lightning.skill_sources == ()
    omni_build, _models = build()
    assert SkillTools().contribute(replace_agent(omni_build, omni)).skill_tools != ()
    assert SkillTools().contribute(replace_agent(omni_build, lightning)) == Contribution()

    guide = json.loads((SKILLS_DIR / "axis-learning" / "al-guide-create" / "examples" /
                        "w41-regions-of-the-united-states.json").read_text())
    guide["sections"][0]["questions"][0]["parts"][0]["map"] = "mars"

    class Claims:
        def contribute(self, built):
            return Contribution(claims=frozenset(built.agent.tools))

    def ran(*calls):
        model = Recording(messages=iter([*[AIMessage(content="", tool_calls=[{"id": f"c{n}", "name": name, "args": args}])
                                           for n, (name, args) in enumerate(calls)], AIMessage(content="done")]))
        graph = AgentBuilder(registry, FLEET, [*standard(), Claims()], store=store, server_url="http://x",
                             model_for=lambda card: model).build("axis-omni")
        out = graph.invoke({"messages": [{"role": "user", "content": "Write the guide."}]},
                           {"configurable": {"assistant_id": "axis-omni"}},
                           context=RunContext(tenant_id="axis-test", team_id="t", acting_for="axis-learning/h1"))
        return [str(m.content) for m in out["messages"] if isinstance(m, ToolMessage)]

    before = ran(("check_guide", {"guide": guide}))
    assert "not a valid tool" in before[0] or "unknown" in before[0].lower()           # not shown until the skill is read
    after = ran(("read_file", {"file_path": "/skills/axis-learning/al-guide-create/SKILL.md", "limit": 5}),
                ("check_guide", {"guide": guide}))
    assert 'uses map "mars"' in after[1]


def replace_agent(built, agent):
    from dataclasses import replace
    return replace(built, agent=agent)


class Settings(GenericFakeChatModel):
    """Records the per-request settings (`model.bind(**model_settings)`) of each model call."""

    seen: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(kwargs)
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def settings_of(acting_for, call):
    model = Settings(messages=iter([AIMessage(content="done")]))
    agent = create_agent(model=model, middleware=[PlatformCalls()], system_prompt="Base.")
    agent.invoke({"messages": [{"role": "user", "content": "Copy the photos."}], "call": call},
                 {"configurable": {"langgraph_auth_user": caller(acting_for)}})
    return model.seen[0]


def test_a_call_can_run_its_model_calls_with_thinking_off():
    assert load(AXIS, "copy").model == {"thinking": False} and load(AXIS, "guide").model is None
    assert "Reply with only the copy" in load(AXIS, "copy").text
    off = settings_of("axis-learning/visitor-7", "copy")  # the copy call: nothing to reason about, so it doesn't think
    assert off["chat_template_kwargs"] == {"enable_thinking": False} and off["thinking_token_budget"] is None
    for call in ("guide", "check"):  # the guide thinks (the card's mode), and a typed check reads the head
        kept = settings_of("axis-learning/visitor-7", call)
        assert "chat_template_kwargs" not in kept and "thinking_token_budget" not in kept


def test_a_calls_settings_are_thinking_true_or_false_and_nothing_else():
    assert call_settings(None) is None and call_settings("") is None
    assert call_settings('{"thinking": false}') == {"thinking": False} and call_settings('{"thinking": true}') == {"thinking": True}
    for bad in ('{"thinking": "no"}', '{"temperature": 0.2}', '{"thinking": false, "temperature": 0.2}', "[]", "false"):
        with pytest.raises(ValueError, match='platform x call y: model settings are a JSON object with only "thinking"'):
            call_settings(bad, "platform x call y")


def test_thinking_off_replaces_the_cards_template_and_budget_in_the_request_the_model_sends():
    from agent_harness.context.fleet import chat_model
    omni = chat_model(FLEET[OMNI])
    inputs = [{"role": "user", "content": "Copy the photos."}]
    card = omni._get_payload(inputs, stop=None)  # the card's mode: thinking on, with its budget
    assert card["chat_template_kwargs"] == {"enable_thinking": True, "reasoning_budget": 16384}
    assert card["thinking_token_budget"] == 16384 + 1024
    off = omni._get_payload(inputs, stop=None, **THINKING_OFF)  # the call's: the card's sampling, no thought
    assert off["chat_template_kwargs"] == {"enable_thinking": False} and "thinking_token_budget" not in off
    assert {k: v for k, v in off.items() if k not in THINKING_OFF} == {k: v for k, v in card.items() if k not in THINKING_OFF}
