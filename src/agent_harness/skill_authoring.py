"""Agent-authored skill bundles: stock discovery, bounded inspection and sandbox resource transfer.

File creation and editing use Deep Agents' existing file tools. This module never executes authored code;
execution stays with the configured sandbox and its existing command/policy checks.
"""

import ast
import hashlib
import json
import posixpath
import re
from pathlib import PurePosixPath
from uuid import uuid4

import yaml
from deepagents.backends import CompositeBackend
from deepagents.backends.protocol import SandboxBackendProtocol
from deepagents.middleware.skills import SkillsState
from langchain.agents.middleware import AgentMiddleware
from langchain.tools import tool

NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LINK = re.compile(r"!?\[[^\]]*\]\(<?([^\s)>]+)>?(?:\s+['\"][^)]*)?\)")
SCHEME = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:")  # a link with one (https:, mailto:) isn't a bundle path
SKILL_MD = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)(.*)\Z", re.DOTALL)
MAX_FILES = 128
MAX_BYTES = 8 * 1024 * 1024
MAX_DESCRIPTION = 1024
MAX_LINES = 500  # past this, SKILL.md should move conditional detail into references


class RefreshSkillCatalog(AgentMiddleware):
    """Reload the skill catalog at each run boundary, so it lists what another thread or team member wrote since:
    Deep Agents' `SkillsMiddleware`, after this one, reloads every source when `skills_metadata` is None."""

    state_schema = SkillsState

    def before_agent(self, state, runtime):
        return {"skills_metadata": None}

    async def abefore_agent(self, state, runtime):
        return {"skills_metadata": None}


def _directory(path, sources):
    if not isinstance(path, str) or "\\" in path or "\x00" in path:
        raise ValueError("skill_path is a directory in a configured skill library")
    path = path.rstrip("/")
    if not any(path.startswith(source) and NAME.fullmatch(path[len(source):])
               and len(path[len(source):]) <= 64 for source in sources):
        raise ValueError("skill_path must name one skill directly inside a configured library")
    return path


def _load_bundle(backend, path, sources):
    path = _directory(path, sources)
    prefix = path + "/"
    files = _download(backend, _listing(backend, prefix), prefix)
    if sum(len(content) for content in files.values()) > MAX_BYTES:
        raise ValueError(f"A skill bundle may contain at most {MAX_BYTES} bytes; keep large artifacts external")
    return path, files


def _listing(backend, prefix):
    """Every file under the skill directory, sorted. Raises ValueError for a listing that is incomplete, too long,
    or names a path outside the directory."""
    found = backend.glob("**", path=prefix)
    if found.error or getattr(found, "truncated", False):
        raise ValueError(found.error or "Resource listing is incomplete; narrow the skill bundle")
    paths = sorted({entry["path"] for entry in found.matches or [] if not entry.get("is_dir")})
    if len(paths) > MAX_FILES:
        raise ValueError(f"A skill bundle may contain at most {MAX_FILES} files")
    if not all(_inside(item, prefix) for item in paths):
        raise ValueError("A listed resource is outside the skill directory")
    return paths


def _inside(item, prefix):
    """`item` is a plain path under `prefix`: no `.`, `..` or empty segments, no backslash or NUL."""
    if not item.startswith(prefix) or "\\" in item or "\x00" in item:
        return False
    return all(part not in {".", "..", ""} for part in item[len(prefix):].split("/"))


def _download(backend, paths, prefix):
    """The listed files' bytes, by path relative to the skill directory. Raises ValueError unless every file came
    back as asked."""
    responses = backend.download_files(paths)
    if len(responses) != len(paths):
        raise ValueError("Not all skill resources were returned")
    files = {}
    for requested, response in zip(paths, responses, strict=True):
        if response.path != requested or response.error or response.content is None:
            raise ValueError(f"Cannot read resource {requested}: {response.error or 'missing content'}")
        files[requested[len(prefix):]] = response.content
    return files


def validate_bundle(name, files):
    """Structural checks over bytes, without executing scripts or treating resource text as authority."""
    errors, warnings, metadata = [], [], {}
    try:
        text = files.get("SKILL.md", b"").decode("utf-8")
        metadata, instructions = _frontmatter(text)
        errors += _skill_md_errors(name, metadata, instructions)
        if len(text.splitlines()) > MAX_LINES:
            warnings.append(f"SKILL.md exceeds {MAX_LINES} lines; move conditional detail into references")
        errors += _link_errors(instructions, files)
    except (UnicodeError, ValueError, yaml.YAMLError) as exc:
        errors.append(str(exc))
        metadata = {}
    errors += _python_errors(files)
    manifest = [{"path": path, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
                for path, content in sorted(files.items())]
    description = metadata.get("description")
    return {"valid": not errors, "name": name, "description": description if isinstance(description, str) else None,
            "errors": errors, "warnings": warnings, "files": manifest,
            "sha256": hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
            "checks": "frontmatter, explicit SKILL.md resource links and Python syntax; scripts were not run"}


def _frontmatter(text):
    """SKILL.md's YAML frontmatter (a mapping) and the instructions after it. Raises ValueError or YAMLError."""
    match = SKILL_MD.match(text)
    if not match:
        raise ValueError("SKILL.md needs YAML frontmatter followed by instructions")
    metadata = yaml.safe_load(match[1])
    if not isinstance(metadata, dict):
        raise ValueError("SKILL.md frontmatter must be a mapping")
    return metadata, match[2]


def _skill_md_errors(name, metadata, instructions):
    errors = []
    if metadata.get("name") != name:
        errors.append("The frontmatter name must match the skill directory")
    description = metadata.get("description")
    if not isinstance(description, str) or not 1 <= len(description.strip()) <= MAX_DESCRIPTION:
        errors.append(f"description must be a non-empty string of at most {MAX_DESCRIPTION} characters")
    if not instructions.strip():
        errors.append("SKILL.md needs instructions after its frontmatter")
    return errors


def _link_errors(instructions, files):
    """Explicit inline links, images included, that leave the bundle or name a file it lacks. Code examples and
    bare paths need a separate review."""
    errors = []
    for target in LINK.findall(instructions):
        if target.startswith("#") or SCHEME.match(target):
            continue
        target = target.split("#", 1)[0].split("?", 1)[0]
        normalized = posixpath.normpath(target)
        if target.startswith("/") or "\\" in target or normalized == ".." or normalized.startswith("../"):
            errors.append(f"Resource link escapes this bundle: {target}")
        elif normalized not in files:
            errors.append(f"Missing linked resource: {target}")
    return errors


def _python_errors(files):
    errors = []
    for path, content in files.items():
        if not path.endswith(".py"):
            continue
        try:
            ast.parse(content, filename=path)
        except (SyntaxError, UnicodeError, ValueError) as exc:
            errors.append(f"Python syntax in {path}: {exc}")
    return errors


def inspect_bundle(backend, skill_path, sources):
    path, files = _load_bundle(backend, skill_path, sources)
    return validate_bundle(PurePosixPath(path).name, files), files


def resource_tools(backend, sources):
    """Tools receive only this agent's configured libraries and participate in standard tool policy."""
    sources = tuple(sources)

    @tool
    def inspect_skill(skill_path: str) -> dict:
        """Validate a skill directory in your configured libraries and list its resource manifest.

        Use after writing SKILL.md and its references, scripts and assets. Checks structure, linked
        resource existence and Python syntax; does not execute code or certify the workflow's behavior.
        """
        try:
            report, _ = inspect_bundle(backend, skill_path, sources)
            return report
        except ValueError as exc:
            return {"valid": False, "errors": [str(exc)]}

    @tool
    def stage_skill_resources(skill_path: str) -> dict:
        """Copy a validated skill bundle into the configured execution sandbox, preserving relative paths.

        Returns the actual sandbox directory and a content manifest. Use it before execute runs a stored
        skill script or copies an asset. It requires a sandbox with a workspace root; it never runs code.
        Edits to the sandbox copy do not update the durable skill. Call again after changing a resource.
        """
        try:
            return _stage(backend, *inspect_bundle(backend, skill_path, sources))
        except ValueError as exc:
            return {"valid": False, "execution_ready": False, "errors": [str(exc)]}

    inspect_skill.metadata = {"harness": {"effect": "read", "egress": []}}
    stage_skill_resources.metadata = {"harness": {"effect": "edit", "egress": []}}
    return inspect_skill, stage_skill_resources


def _stage(backend, report, files):
    """Copy a valid bundle into a fresh directory of the sandbox's workspace; the report says whether that copy is
    ready to run from. Raises ValueError for a sandbox root that isn't an absolute workspace path."""
    if not report["valid"]:
        return {**report, "execution_ready": False}
    sandbox = backend.default if isinstance(backend, CompositeBackend) else backend
    root = getattr(sandbox, "root", None)
    if not isinstance(sandbox, SandboxBackendProtocol) or not isinstance(root, str):
        return {**report, "execution_ready": False,
                "error": "No execution sandbox with a workspace root is configured. References and text "
                         "templates remain usable with read_file; configure AgentSandbox to run scripts."}
    if not root.startswith("/") or ".." in PurePosixPath(root).parts:
        raise ValueError("The configured sandbox root must be an absolute workspace path")
    destination = f"{root.rstrip('/')}/.harness/skills/{uuid4().hex}/{report['name']}"
    uploads = [(f"{destination}/{path}", content) for path, content in sorted(files.items())]
    replies = sandbox.upload_files(uploads)
    if len(replies) != len(uploads) or any(r.error for r in replies):
        return {**report, "execution_ready": False,
                "error": "Sandbox resource transfer was incomplete; do not run this copy",
                "transfer_errors": [r.error for r in replies if r.error]}
    return {**report, "execution_ready": True, "directory": destination,
            "note": "Files were staged; no script has run. Use the sandbox execute tool for execution."}
