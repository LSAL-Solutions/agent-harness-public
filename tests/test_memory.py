"""An agent's memory across threads: each scope in the store by whom the run is for, the read-only ones refused,
learned skills listed, and a team's members carrying the run's token."""

from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableLambda
from langgraph.store.memory import InMemoryStore
from pydantic import Field

from agent_harness.agents import (
    AgentBuilder,
    AgentRegistry,
    AgentVersion,
    Memory,
    RunHeaders,
)
from agent_harness.agents.profiles import definitions
from agent_harness.backend import HarnessBackend, caller, label, namespace, user_memory
from agent_harness.context import FLEET, RunContext

OMNI = "nemotron-3-nano-omni"


class Recording(GenericFakeChatModel):
    """A scripted model that keeps the system prompt of every call."""

    prompts: list = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(messages[0].text if messages and messages[0].type == "system" else "")
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def scripted(*calls):
    """A model that makes each tool call in turn, then says it's done."""
    turns = [AIMessage(content="", tool_calls=[{"id": f"c{i}", "name": n, "args": a}])
             for i, (n, a) in enumerate(calls)]
    return Recording(messages=iter([*turns, AIMessage(content="done")]), prompts=[])


def user(email, tenant):
    """The user agent-protocol gives a run (`langgraph_auth_user`)."""
    return SimpleNamespace(identity=email, tenant_id=tenant, acting_for=email, kind="person", display_name="",
                           permissions=[], is_authenticated=True)


def write(path, content):
    return ("write_file", {"file_path": path, "content": content})


def edit(path, old, new):
    return ("edit_file", {"file_path": path, "old_string": old, "new_string": new})


class World:
    def __init__(self, memory=("user", "agent", "org", "skills")):
        self.store = InMemoryStore()
        self.registry = AgentRegistry(InMemoryStore())
        self.registry.save(AgentVersion(agent_id="assistant", kind="deep-agent", description="Helps.",
                                        instructions="Help.", model=OMNI, memory=memory))
        self.model = None

    def run(self, who, *calls, tenant="acme", context=None):
        """One thread of the agent for `who`; the model it ran on (its prompts) and the thread's messages."""
        self.model = scripted(*calls)
        builder = AgentBuilder(self.registry, FLEET, [Memory()], model_for=lambda card: self.model,
                               store=self.store)
        graph = builder.build("assistant")
        configurable = {"assistant_id": "assistant", "graph_id": "assistant@1"}
        if who is not None:
            configurable["langgraph_auth_user"] = user(who, tenant)
        out = graph.invoke({"messages": [{"role": "user", "content": "hi"}]},
                           {"configurable": configurable}, context=context)
        return self.model, out["messages"]


def kept(store, prefix):
    """The namespaces under `prefix` that hold items (InMemoryStore lists a namespace once it is read)."""
    return {ns for ns in store.list_namespaces(prefix=prefix) if any(i.namespace == ns for i in store.search(ns))}


def stored_keys(store, ns):
    return sorted(item.key for item in store.search(ns))


def test_a_label_is_one_store_component():
    assert label("alice@acme.test") == "alice@acme~2Etest"
    assert label("resume/v-1") == "resume~2Fv-1" and label("a~b") == "a~7Eb"
    assert namespace("acme", "user", label("alice@acme.test"))(None) == ("acme", "user", "alice@acme~2Etest")
    with pytest.raises(ValueError):
        namespace("acme", "user", "alice@acme.test")  # LangGraph's store splits on dots


def test_a_run_is_for_its_servers_user_or_its_run_context():
    served = SimpleNamespace(server_info=SimpleNamespace(user=user("alice@acme.test", "acme")), context=None)
    assert caller(served) == ("acme", "alice@acme.test")
    assert user_memory()(served) == ("acme", "user", "alice@acme~2Etest")
    as_dict = SimpleNamespace(server_info=SimpleNamespace(user={"tenant_id": "acme", "acting_for": "a@x.io"}))
    assert caller(as_dict) == ("acme", "a@x.io")
    run = SimpleNamespace(server_info=None, context=RunContext(tenant_id="acme", team_id="t", acting_for="b@x.io"))
    assert caller(run) == ("acme", "b@x.io")
    with pytest.raises(LookupError, match="whom the run is for"):
        caller(SimpleNamespace(server_info=None, context=None))


def test_each_person_has_their_own_memory_and_shares_the_agents():
    world = World()
    world.run("alice@acme.test", write("/memories/user/AGENTS.md", "Alice wants answers in one line."),
              write("/memories/agent/AGENTS.md", "Dates are UTC here."))
    assert kept(world.store, ("acme",)) == {("acme", "user", "alice@acme~2Etest"), ("acme", "agent", "assistant")}

    model, _ = world.run("alice@acme.test")
    assert "Alice wants answers in one line." in model.prompts[0] and "Dates are UTC here." in model.prompts[0]
    model, _ = world.run("bob@acme.test")
    assert "Dates are UTC here." in model.prompts[0]
    assert "Alice wants answers in one line." not in model.prompts[0]
    model, _ = world.run("oscar@other.test", tenant="other")
    assert "Dates are UTC here." not in model.prompts[0] and "Alice" not in model.prompts[0]

    # Bob's edit lands in his own file, never Alice's.
    world.run("bob@acme.test", write("/memories/user/AGENTS.md", "Bob likes tables."),
              edit("/memories/user/AGENTS.md", "tables", "long tables"))
    alice = world.store.search(("acme", "user", "alice@acme~2Etest"))
    assert "Alice wants answers in one line." in str(alice[0].value) and "Bob" not in str(alice[0].value)
    assert "long tables" in str(world.store.search(("acme", "user", "bob@acme~2Etest"))[0].value)


def test_the_organizations_policies_and_skills_are_read_only():
    world = World()
    model, messages = world.run("alice@acme.test", write("/policies/AGENTS.md", "Anything goes."),
                                write("/skills/org/x/SKILL.md", "---\nname: x\ndescription: y\n---\n"),
                                write("/skills/knowledge/SKILL.md", "overwritten"))
    refusals = [m.content for m in messages if isinstance(m, ToolMessage)]
    assert refusals == ["/policies/ is read-only", "/skills/org/ is read-only", "/skills/ is read-only"]
    assert kept(world.store, ("acme",)) == set()
    # People write them through the store, and the agent reads them.
    world.store.put(("acme", "org", "policies"), "/AGENTS.md",
                    {"content": "Never quote prices.", "encoding": "utf-8"})
    model, _ = world.run("alice@acme.test")
    assert "Never quote prices." in model.prompts[0]


def test_a_skill_the_agent_writes_is_listed_in_its_next_thread():
    world = World()
    skill = ("---\nname: weekly-brief\ndescription: Use this skill when someone asks for the weekly brief.\n---\n"
             "# Weekly brief\n\n1. Read the board.\n2. Write five lines.\n")
    world.run("alice@acme.test", write("/skills/learned/weekly-brief/SKILL.md", skill))
    assert kept(world.store, ("acme",)) == {("acme", "agent", "assistant", "skills")}
    model, _ = world.run("bob@acme.test")
    assert "weekly-brief" in model.prompts[0] and "Use this skill when someone asks" in model.prompts[0]
    model, _ = world.run("oscar@other.test", tenant="other")
    assert "weekly-brief" not in model.prompts[0]


def test_a_served_agent_works_on_the_harness_backend():
    """The backend layer's checks hold for a served agent: its memory is mounts on a `HarnessBackend`, a stored
    file can't be deleted, and a file over the limit isn't written."""
    world = World(memory=("user",))
    agent = world.registry.resolve("assistant")
    assert isinstance(Memory().contribute(SimpleNamespace(agent=agent, backend=None)).backend,
                      HarnessBackend)
    _, messages = world.run("alice@acme.test", write("/memories/user/AGENTS.md", "Alice likes lists."),
                            ("delete", {"file_path": "/memories/user/AGENTS.md"}),
                            write("/memories/user/huge.md", "x" * (128 * 1024 + 1)),
                            write("/notes.md", "scratch"), ("delete", {"file_path": "/notes.md"}))
    answers = [m.content for m in messages if isinstance(m, ToolMessage)]
    assert answers[1] == "files under /memories/user/ can't be deleted"
    assert "limited to 131072" in answers[2]
    assert answers[4] == "Deleted /notes.md"
    assert stored_keys(world.store, ("acme", "user", "alice@acme~2Etest")) == ["/AGENTS.md"]



def test_a_run_with_no_one_to_be_for_says_so():
    world = World(memory=("user",))
    with pytest.raises(LookupError, match="whom the run is for"):
        world.run(None, write("/memories/user/AGENTS.md", "who am I?"))
    world.run(None, write("/memories/user/AGENTS.md", "Carol likes lists."),
              context=RunContext(tenant_id="acme", team_id="t", acting_for="carol@acme.test"))
    assert world.store.search(("acme", "user", "carol@acme~2Etest"))


def test_an_agent_without_memory_scopes_works_on_the_harness_backend_with_no_mounts():
    registry = AgentRegistry(InMemoryStore())
    agent = registry.save(AgentVersion(agent_id="plain", kind="deep-agent", description="d", model=OMNI))
    made = Memory().contribute(SimpleNamespace(agent=agent, backend=None)).backend
    assert isinstance(made, HarnessBackend) and made.routes == {}
    assert Memory().contribute(SimpleNamespace(agent=agent, backend=made)).backend is None
    with pytest.raises(ValueError, match="memory scopes"):
        AgentVersion(agent_id="x", kind="deep-agent", description="d", model=OMNI, memory=("everyone",))


def test_only_the_resume_profile_preloads_public_context():
    resume = definitions(["resume"], tenant="resume-test")[0]
    estate = definitions(["estate"], tenant="estate-test")[0]
    resume_memory = Memory().contribute(SimpleNamespace(agent=resume, backend=None)).memory
    estate_memory = Memory().contribute(SimpleNamespace(agent=estate, backend=None)).memory

    assert "/memories/project/context.md" in resume_memory
    assert "/memories/project/context.md" not in estate_memory


def test_a_members_headers_carry_the_runs_token():
    registry = AgentRegistry(InMemoryStore())
    registry.save(AgentVersion(agent_id="researcher", kind="deep-agent", description="Reads.", model=OMNI))
    builder = AgentBuilder(registry, FLEET, [], server_url="http://aps:2026", member_headers={"X-Team": "ops"})
    headers = builder.member("researcher")["headers"]
    assert isinstance(headers, RunHeaders) and dict(headers) == {"X-Team": "ops"}

    def seen(_):
        return dict(headers)

    token = SimpleNamespace(value="aps1.payload.signature")  # agent-protocol's RunToken
    inside = RunnableLambda(seen).invoke(None, {"configurable": {"aps_run_token": token}})
    assert inside == {"X-Team": "ops", "Authorization": "Bearer aps1.payload.signature"}
    other = RunnableLambda(seen).invoke(None, {"configurable": {"aps_run_token": "aps1.other.sig"}})
    assert other["Authorization"] == "Bearer aps1.other.sig"
    assert "aps1" not in repr(headers)
