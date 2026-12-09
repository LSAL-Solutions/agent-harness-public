"""The tools a skill library brings: a skill lists them in its `SKILL.md` (`metadata.include_tools`), and an agent that
loads the library is shown them once it reads the skill (Deep Agents' `SkillsMiddleware`). Until then calling one is an
unknown tool, so a tool is on an agent's prompt only when the skill it belongs to is the work in hand.

`SKILL_TOOLS` names each tool, the library it belongs to and how it is made. An agent gets a tool when its record loads
that library (`skill_sources`); `agents.capabilities.SkillTools` hands them to the skills middleware.

| Tool | Library | What |
|---|---|---|
| `check_guide` | `axis-learning` | Axis Learning's guide checks on a written study guide (`tools.guide_check`) |
"""

SKILL_TOOLS = {
    "check_guide": ("axis-learning", lambda: _guide_check().check_guide_tool()),
}


def _guide_check():
    from agent_harness.tools import guide_check
    return guide_check


def libraries_loaded(skill_sources):
    """The library names an agent's skill sources are (`/skills/<library>/...`)."""
    return {source.split("/")[2] for source in skill_sources if source.startswith("/skills/") and source.count("/") >= 3}


def tools_for(skill_sources):
    """The skill tools, by name, for an agent with these skill sources: those of the libraries it loads."""
    loaded = libraries_loaded(skill_sources)
    return {name: make() for name, (library, make) in SKILL_TOOLS.items() if library in loaded}
