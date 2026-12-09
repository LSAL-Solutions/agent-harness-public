"""A platform's calls: what a platform adds to an agent's system message, and the rubric one kind of call is graded
against. The platform is the run's caller (agent-protocol's `APS_PLATFORM_KEYS`: its key says which), and the call is
one word in the run's input, so a platform asks for its overlay and its rubric without sending either:

    platforms/<platform_id>/AGENTS.md         added to every call the platform makes
    platforms/<platform_id>/<call>.md          added to a run whose input says {"call": "<call>"}
    platforms/<platform_id>/<call>.rubric.md   that call's rubric, which its answer is graded against
    platforms/<platform_id>/<call>.typed.json  that call's typed contract: its answer is read from the model's typed
                                               head (`typed.TypedResponseMiddleware`), with the readout on the reply
    platforms/<platform_id>/<call>.model.json  that call's model settings: {"thinking": false} runs the call's model
                                               calls with the model's thinking off (a call that only copies a page
                                               out has nothing to reason about; a thinking copy of six photos took
                                               over five minutes, measured on Omni 2026-10-13)

The platform is the one the run acts for (`server_info.user.acting_for`: `platform:<id>`, or `<id>/<visitor>`), which a
team's members inherit, so a member's run gets its leader's overlay. A caller can't name another platform's files, and
a call its platform doesn't ship is refused. A platform with no directory adds nothing.

Before the agent starts, a call's rubric becomes the run's `rubric`, unless the run brought its own; the grader every
agent has (`agents.capabilities.Platforms`) grades the answer against it. `call` stays on the thread, so a follow-up
keeps its overlay and rubric until a run names another call. Each model call's system prompt then ends with the
platform's text, the call's and the rubric: none of it changes during a run, so the prompt's prefix stays cached.
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Annotated, NotRequired

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import AgentState, PrivateStateAttr
from langchain_core.messages import SystemMessage

PLATFORMS = Path(__file__).resolve().parent.parent / "platforms"
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


THINKING_OFF = {"chat_template_kwargs": {"enable_thinking": False}, "thinking_token_budget": None}
"""What a call that turns thinking off adds to each of its model calls: the chat template's switch, replacing the
card's (its reasoning budget goes with it), and no thinking budget (a None is not sent). A request's own kwargs win over
the model's `model_kwargs`, so the card's template and budget are replaced and nothing else of the card changes."""


@dataclass(frozen=True)
class Call:
    platform: str
    name: str
    text: str | None
    rubric: str | None
    typed: object = None    # typed.TypedResponseContract
    model: dict | None = None    # call_settings: {"thinking": false}


def platform_of(runtime):
    """The platform a run acts for (`platform:<id>`, or `<id>/<visitor>`), or None: a person, or no caller."""
    user = getattr(getattr(runtime, "server_info", None), "user", None)
    acting_for = user.get("acting_for") if isinstance(user, dict) else getattr(user, "acting_for", None)
    if not isinstance(acting_for, str):
        return None
    found = acting_for.removeprefix("platform:") if acting_for.startswith("platform:") else (
        acting_for.partition("/")[0] if "/" in acting_for and "@" not in acting_for else None)
    return found if found and NAME.fullmatch(found) else None


def call_settings(text, where="a call"):
    """A call's model settings (`<call>.model.json`), or None for no file: a JSON object with only `"thinking"`, true
    or false (false turns the model's thinking off for the call; true is the model's own mode). Anything else is
    refused, naming `where`."""
    if not text:
        return None
    found = json.loads(text)
    if not isinstance(found, dict) or set(found) - {"thinking"} or not all(isinstance(v, bool) for v in found.values()):
        raise ValueError(f'{where}: model settings are a JSON object with only "thinking": true or false')
    return found


def _read(path):
    return path.read_text(encoding="utf-8").strip() if path.is_file() else None


@cache
def overlay(platform):
    """The text a platform adds to every call it makes, or None."""
    return _read(PLATFORMS / platform / "AGENTS.md") if platform and NAME.fullmatch(platform) else None


@cache
def calls(platform):
    """The calls a platform ships: each `<call>.md`, `<call>.rubric.md`, `<call>.typed.json` or `<call>.model.json` in
    its directory."""
    if not platform or not NAME.fullmatch(platform) or not (PLATFORMS / platform).is_dir():
        return ()
    folder = PLATFORMS / platform
    named = {p.name.removesuffix(".rubric.md").removesuffix(".md") for p in folder.glob("*.md")}
    named |= {p.name.removesuffix(".typed.json") for p in folder.glob("*.typed.json")}
    named |= {p.name.removesuffix(".model.json") for p in folder.glob("*.model.json")}
    return tuple(sorted(named - {"AGENTS"}))


@cache
def load(platform, name):
    """The call `name` of `platform`; LookupError, naming the platform's calls, when it ships no such call."""
    if not isinstance(name, str) or name not in calls(platform):
        shipped = ", ".join(calls(platform)) or "none"
        raise LookupError(f"platform {platform or '(none: this run is not a platform call)'} has no call "
                          f"{name!r} (its calls: {shipped})")
    from agent_harness.typed.contract import TypedResponseContract
    folder = PLATFORMS / platform
    typed = _read(folder / f"{name}.typed.json")
    return Call(platform, name, _read(folder / f"{name}.md"), _read(folder / f"{name}.rubric.md"),
                TypedResponseContract.from_dict(json.loads(typed)) if typed else None,
                call_settings(_read(folder / f"{name}.model.json"), f"platform {platform} call {name}"))


def call_contract(request):
    """The typed contract of the platform call a model call's run makes (`"call"` in its input), or None."""
    name = request.state.get("call")
    return load(platform_of(request.runtime), name).typed if name else None


class CallState(AgentState):
    call: NotRequired[str | None]
    """The platform's call this thread makes (a run's input)."""
    rubric: NotRequired[str]
    _call_rubric: NotRequired[Annotated[str, PrivateStateAttr]]


class PlatformCalls(AgentMiddleware):
    """Adds the run's platform's text, its call's and the call's rubric to the system prompt, the rubric to the run, and
    the call's model settings (thinking off) to each model call."""

    state_schema = CallState

    def before_agent(self, state, runtime):
        name = state.get("call")
        if not name:
            return None
        call = load(platform_of(runtime), name)
        if call.rubric and state.get("rubric") in (None, "", state.get("_call_rubric")):
            return {"rubric": call.rubric, "_call_rubric": call.rubric}
        return None

    async def abefore_agent(self, state, runtime):
        return self.before_agent(state, runtime)

    def _told(self, request):
        platform = platform_of(request.runtime)
        parts = [overlay(platform)]
        name = request.state.get("call")
        if name:
            call = load(platform, name)
            parts.append(call.text)
            rubric = request.state.get("rubric")
            if rubric and rubric == request.state.get("_call_rubric"):
                parts.append(f"Your answer is graded against this rubric:\n{rubric}")
        text = "\n\n".join(p for p in parts if p)
        if not text:
            return request
        text = f"<platform>\n{text}\n</platform>"
        if request.system_message is not None:
            content = [*request.system_message.content_blocks, {"type": "text", "text": f"\n\n{text}"}]
        else:
            content = [{"type": "text", "text": text}]
        return request.override(system_message=SystemMessage(content=content))

    def _configured(self, request):
        """The request with the call's model settings: thinking off, when the call says so."""
        name = request.state.get("call")
        settings = load(platform_of(request.runtime), name).model if name else None
        if not settings or settings.get("thinking") is not False:
            return request
        return request.override(model_settings={**request.model_settings, **THINKING_OFF})

    def wrap_model_call(self, request, handler):
        return handler(self._configured(self._told(request)))

    async def awrap_model_call(self, request, handler):
        return await handler(self._configured(self._told(request)))
