"""The skills the harness ships (`src/agent_harness/skills/`), as a read-only mount at `/skills/`.

Each is a directory with a `SKILL.md` (Agent Skills format). A skill may bring tools with `metadata.include_tools`;
Deep Agents' `SkillsMiddleware` shows them to the model only after it reads the skill (`read_file`).
"""

from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"
SKILLS_PREFIX = "/skills/"


def skills_root(library):
    """Where a library directory keeps its skills: itself, or, for a library vendored whole from an Agent Skills
    repository (a git submodule: nvidia = github.com/NVIDIA/skills), that repository's own `skills/` directory. Told
    apart by layout, never by a list: no skill directly under the library, and a `skills/` directory beside its files."""
    nested = library / "skills"
    if nested.is_dir() and not any((p / "SKILL.md").is_file() for p in library.iterdir() if p.is_dir()):
        return nested
    return library


def library_root(name):
    """The shipped library `name`'s skill directory (skills_root)."""
    return skills_root(SKILLS_DIR / name)


def library_source(name):
    """The /skills/ path a profile's library is read from (a Deep Agents skill source: one skill per subdirectory)."""
    return SKILLS_PREFIX + library_root(name).relative_to(SKILLS_DIR).as_posix() + "/"


def skills_backend():
    """The shipped skills as a filesystem backend rooted at their directory."""
    from deepagents.backends.filesystem import FilesystemBackend
    return FilesystemBackend(root_dir=SKILLS_DIR, virtual_mode=True)


def skill_libraries():
    """The shipped skill libraries: each directory under `skills/` with skills of its own, one per subdirectory of its
    skills_root. A capability's own skill (`knowledge`, `tensors`: a SKILL.md at the top) makes no library."""
    return sorted(d.name for d in SKILLS_DIR.iterdir()
                  if d.is_dir() and any((p / "SKILL.md").is_file() for p in skills_root(d).iterdir() if p.is_dir()))
