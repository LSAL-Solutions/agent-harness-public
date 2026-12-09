"""Checks for the skill libraries the harness ships (`src/agent_harness/skills/`).

Ported from the gates of the skill collections the harness imports (alirezarezvani/claude-skills `scripts/`:
check_frontmatter, check_skill_names, check_paths, check_model_freshness, smoke_scripts, smoke_json_output and
audit_skills), applied to this layout and to the harness's own validator, `skill_authoring.validate_bundle`.
`tests/test_skill_libraries.py` runs the same checks in the suite. Needs agent-harness[deepagents].

    python scripts/skill_libraries.py check   # every gate below; exit 1 on any finding
    python scripts/skill_libraries.py smoke   # each skill script's --help (and --sample JSON), in a scratch copy,
                                              # and each Node script's `node --check` and import, offline
    python scripts/skill_libraries.py audit   # the advisory review checklist, per skill and library
"""

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
SKILLS = SRC / "agent_harness" / "skills"
PROFILES = SRC / "agent_harness" / "agent_profiles"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from agent_harness.backend.skills import skills_root
from agent_harness.skill_authoring import MAX_BYTES, MAX_FILES, NAME, validate_bundle

# The Agent Skills frontmatter fields (agentskills.io/specification); Deep Agents reads the same set.
SPEC_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
# Library names the Memory capability mounts over /skills/ itself.
RESERVED_LIBRARIES = {"learned", "org"}
# Imported skills name the upstream directory at the commit they came from.
UPSTREAMS = {
    "https://github.com/alirezarezvani/claude-skills/tree/19392f7/": "MIT",
    "https://github.com/Jeffallan/claude-skills/tree/1be15d8/": "MIT",
    "https://github.com/GoldLegendW80/llm-video-maker/tree/cee12add24317c50f8a9f9de93749089a59d9f99/": "MIT",
    "https://github.com/Jakeschincariol/instagram-agent-skill/tree/d03c56bb598be770c60b201f94237e5d1a4268a6/": "MIT",
    "https://github.com/pytorch/pytorch/tree/707d9a4d983190c61900c305e60d1d4f09f70562/": "BSD-3-Clause",
    "https://github.com/anthropics/skills/tree/9d630808e4add0a7146de4af9384155d5dee350a/": "Apache-2.0",
    "https://github.com/obra/superpowers/tree/8ca22dba9a94f28898bbce59f2537ff4d87c747d/": "MIT",
    "https://github.com/langchain-ai/langsmith-skills/tree/1fb52e836f2d9f8d95c9f0b27d796ab20dac34d1/": "MIT",
}
# Platform packaging for other agent hosts; none of it means anything here.
PACKAGING = {".claude-plugin", "plugin.json", "marketplace.json", "CLAUDE.md", ".codex", ".codex-plugin", ".gemini",
             ".vibe", ".hermes", ".mcp.json", ".gitignore", ".DS_Store"}
MODEL_ID = re.compile(r"\bclaude-(?:opus|sonnet|haiku|instant|\d)[\w.-]*", re.IGNORECASE)
TEXT = {".md", ".py", ".mjs", ".js", ".json", ".yaml", ".yml", ".txt", ".csv", ".html", ".sh", ".xml"}
# The skill scripts the smoke runs: stdlib Python, and Node ES modules (Node 22, on PATH here and on CI).
SCRIPT_SUFFIXES = {".py", ".mjs"}

# Bundle-relative paths a SKILL.md names (`scripts/x.py`, `references/x.md`), and harness paths to other skills.
BUNDLE_PATH = re.compile(r"(?<![\w./{}$<>*~-])(?:references|scripts|assets|templates)/[\w./-]*?\w"
                         r"\.(?:py|mjs|js|md|sh|json|ya?ml|csv|txt|html|xml)\b")
HARNESS_PATH = re.compile(r"(?<![\w.-])/skills/(?!learned/|org/)([a-z0-9-]+)/([a-z0-9-]+)(/[\w./-]*)?")
LINK = re.compile(r"!?\[[^\]]*\]\(<?([^\s)>]+)>?(?:\s+['\"][^)]*)?\)")
FENCE = re.compile(r"^\s*(```|~~~)")
CODE_SPAN = re.compile(r"`[^`]*`")
SCHEME = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:")

# Known false positives of the path check: (<skill id>/<file> glob, <path> glob) -> reason.
PATH_EXCEPTIONS = {}

# Skill scripts that cannot answer --help here: <path under skills/> -> reason. Only for a script that has no --help
# (make-video's Node scripts read it as an input path) or needs the network or a dependency the harness doesn't
# install; never to hide a crash. A Node script listed here still parses (`node --check`) and imports offline.
_NO_HELP = "no --help: it reads the flag as {}, which doesn't exist, and exits 1"
HELP_EXCEPTIONS = {
    "marketing/make-video/scripts/analyze-codebase.mjs": _NO_HELP.format("the repository path") + "; with no "
    "argument it analyzes the working directory and writes facts.json there",
    "marketing/make-video/scripts/capture-demo.mjs": "no --help: without --url it prints its usage and exits 1; a "
    "run records a live page with Google Chrome through playwright-core, which the harness doesn't install",
    "marketing/make-video/scripts/fetch-assets.mjs": _NO_HELP.format("the manifest path") + "; a run downloads "
    "from the asset providers",
    "marketing/make-video/scripts/normalize-transcript.mjs": _NO_HELP.format("the transcript path"),
    "marketing/make-video/scripts/plan-scenes.mjs": _NO_HELP.format("the transcript path"),
    "marketing/make-video/scripts/validate-brief.mjs": _NO_HELP.format("the brief path"),
    "pytorch/triaging-issues/scripts/validate_issue_target.py": "no --help: a Claude Code PreToolUse hook (the skill's frontmatter hooks, kept as metadata.claude-code-hooks) that reads the pending tool call as JSON on stdin and refuses anything else; the harness runs no hooks",
    "pytorch/triaging-issues/scripts/validate_labels.py": "no --help: a Claude Code PreToolUse hook (the skill's frontmatter hooks, kept as metadata.claude-code-hooks) that reads the pending tool call as JSON on stdin and refuses anything else; the harness runs no hooks",
}
HELP_TIMEOUT = 15


class Skill:
    def __init__(self, library, path):
        self.library, self.path, self.name = library, path, path.name

    @property
    def id(self):
        return f"{self.library}/{self.name}" if self.library else self.name

    def files(self):
        """The bundle as it ships: package data excludes bytecode (pyproject's exclude-package-data)."""
        return {p.relative_to(self.path).as_posix(): p.read_bytes() for p in sorted(self.path.rglob("*"))
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}

    def frontmatter(self):
        text = (self.path / "SKILL.md").read_text(encoding="utf-8")
        match = re.match(r"\A---\r?\n(.*?)\r?\n---", text, re.DOTALL)
        return yaml.safe_load(match[1]) if match else None

    def scripts(self):
        folder = self.path / "scripts"
        if not folder.is_dir():
            return []
        return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix in SCRIPT_SUFFIXES)


def libraries():
    return sorted(p for p in SKILLS.iterdir() if p.is_dir() and p.name != "__pycache__")


def vendored(library):
    """A library pulled in whole from an Agent Skills repository (a git submodule: nvidia = github.com/NVIDIA/skills):
    its skills sit in the repository's skills/ directory and are updated by pulling, never edited here."""
    return skills_root(library) != library


def skills():
    """Every curated skill. A library is a directory of skills; `knowledge` is a skill directly under /skills/.
    Vendored libraries are not curated here (vendored_skills): the gates below are for skills this repository edits."""
    found = []
    for library in libraries():
        if (library / "SKILL.md").is_file():
            found.append(Skill(None, library))
        elif not vendored(library):
            found += [Skill(library.name, p) for p in sorted(library.iterdir()) if (p / "SKILL.md").is_file()]
    return found


def vendored_skills():
    """The skills of each vendored library, as its repository ships them."""
    return [Skill(library.name, p) for library in libraries() if vendored(library)
            for p in sorted(skills_root(library).iterdir()) if (p / "SKILL.md").is_file()]


def check_layout():
    """Library names, skill names unique across libraries, no stray directories, profiles name real libraries."""
    errors = []
    names = Counter(s.name for s in skills() + vendored_skills())
    errors += [f"skill name {n!r} is used {c} times; names must be unique across libraries"
               for n, c in sorted(names.items()) if c > 1]
    for library in libraries():
        if not NAME.fullmatch(library.name):
            errors.append(f"library {library.name!r} is not a lowercase hyphenated name")
        if library.name in RESERVED_LIBRARIES:
            errors.append(f"library {library.name!r} collides with the /skills/{library.name}/ memory mount")
        if (library / "SKILL.md").is_file() or vendored(library):
            continue  # a capability's own skill (knowledge, tensors), or a vendored repository's own layout
        errors += [f"{library.name}/{p.name} is not a skill directory (no SKILL.md)"
                   for p in sorted(library.iterdir()) if not (p / "SKILL.md").is_file()]
    shipped = {p.name for p in libraries()}
    capability = {p.name for p in libraries() if (p / "SKILL.md").is_file()}
    for spec in json.loads((PROFILES / "profiles.json").read_text(encoding="utf-8")).values():
        for agent in spec["agents"]:
            errors += [f"{agent['agent_id']} names library {lib!r}, which does not ship"
                       for lib in agent["libraries"] if lib not in shipped]
            errors += [f"{agent['agent_id']} names {lib!r} as a library, but it is a capability's own skill"
                       for lib in agent["libraries"] if lib in capability]
    return errors


def check_frontmatter(skill):
    """Spec fields only, string metadata, and the source, author and license every imported skill carries."""
    errors = []
    meta = skill.frontmatter()
    if not isinstance(meta, dict):
        return ["frontmatter is not a YAML mapping"]
    errors += [f"frontmatter key {k!r} is outside the Agent Skills spec" for k in sorted(set(meta) - SPEC_KEYS)]
    if not NAME.fullmatch(str(meta.get("name", ""))) or len(str(meta.get("name", ""))) > 64:
        errors.append("name must be lowercase letters, digits and single hyphens, at most 64 characters")
    for key in ("license", "compatibility"):
        if key in meta and not isinstance(meta[key], str):
            errors.append(f"{key} must be a string")
    if len(str(meta.get("compatibility", ""))) > 500:
        errors.append("compatibility is over 500 characters")
    metadata = meta.get("metadata", {})
    if not isinstance(metadata, dict):
        return errors + ["metadata must be a mapping"]
    errors += [f"metadata.{k} must be a string" for k, v in metadata.items() if not isinstance(v, str)]
    source = metadata.get("source", "")
    upstream = next((u for u in UPSTREAMS if isinstance(source, str) and source.startswith(u)), None)
    if upstream:
        if meta.get("license") != UPSTREAMS[upstream]:
            errors.append(f"an import from {upstream} carries license: {UPSTREAMS[upstream]}")
        if not str(metadata.get("author", "")).strip():
            errors.append("an imported skill names its author in metadata.author")
        if source.rstrip("/").rsplit("/", 1)[-1] != skill.name:
            errors.append(f"metadata.source {source} does not end in the skill's name")
    elif source:
        errors.append(f"metadata.source {source} is not a pinned upstream this harness imports from")
    return errors


def _prose(text):
    """Lines outside fenced code blocks, without inline code spans."""
    inside = False
    for number, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            inside = not inside
        elif not inside:
            yield number, CODE_SPAN.sub("", line)


def check_paths(skill, files=None):
    """Links in every Markdown file stay inside the bundle; paths SKILL.md names exist; /skills/ paths resolve."""
    files = files if files is not None else skill.files()
    errors = []
    for rel, content in files.items():
        if not rel.endswith(".md"):
            continue
        text = content.decode("utf-8")
        if rel != "SKILL.md":  # validate_bundle checks SKILL.md's links
            for number, line in _prose(text):
                for target in LINK.findall(line):
                    target = target.split("#", 1)[0].split("?", 1)[0]
                    if not target or SCHEME.match(target) or ("/" not in target and "." not in target):
                        continue  # anchors, URLs and placeholder targets such as (link)
                    resolved = os.path.normpath(os.path.join(os.path.dirname(rel), target))
                    if target.startswith("/") or resolved.startswith(".."):
                        errors.append(f"{rel}:{number}: link leaves the bundle: {target}")
                    elif resolved not in files and not any(f.startswith(resolved + "/") for f in files):
                        errors.append(f"{rel}:{number}: missing linked resource: {target}")
        if rel == "SKILL.md":
            for number, line in enumerate(text.splitlines(), 1):
                for token in BUNDLE_PATH.findall(line):
                    if token not in files and not _excepted(skill, rel, token):
                        errors.append(f"{rel}:{number}: names {token}, which is not in the bundle")
        for number, line in enumerate(text.splitlines(), 1):
            for match in HARNESS_PATH.finditer(line):
                target = SKILLS / match[1] / match[2] / (match[3] or "").strip("/").rstrip(".")
                if not target.exists() and not _excepted(skill, rel, match[0]):
                    errors.append(f"{rel}:{number}: {match[0]} is not a shipped skill path")
    return errors


def _excepted(skill, rel, token):
    return any(fnmatch.fnmatch(f"{skill.id}/{rel}", f) and fnmatch.fnmatch(token, t) for f, t in PATH_EXCEPTIONS)


def check_bundle(skill, files=None):
    """What inspect_skill and stage_skill_resources need: the file and byte limits; no foreign packaging;
    no model identifiers in what ships."""
    files = files if files is not None else skill.files()
    errors = []
    if len(files) > MAX_FILES:
        errors.append(f"{len(files)} files; inspection and staging take at most {MAX_FILES}")
    if sum(map(len, files.values())) > MAX_BYTES:
        errors.append(f"over {MAX_BYTES} bytes; inspection and staging refuse it")
    for rel, content in files.items():
        parts = rel.split("/")
        if set(parts) & PACKAGING:
            errors.append(f"{rel} is platform packaging for another agent host")
        if Path(rel).suffix in TEXT:
            for number, line in enumerate(content.decode("utf-8", "replace").splitlines(), 1):
                if MODEL_ID.search(line):
                    errors.append(f"{rel}:{number}: model identifier {MODEL_ID.search(line)[0]}")
    return errors


def check(skill):
    """Every gate for one skill: the harness validator, then the ported checks."""
    files = skill.files()
    report = validate_bundle(skill.name, files)
    return (report["errors"] + check_frontmatter(skill) + check_paths(skill, files) + check_bundle(skill, files))


def scripts():
    """(skill, script) for every scripts/*.py and scripts/*.mjs a skill ships."""
    return [(s, p) for s in skills() for p in s.scripts()]


def run_script(skill, script, scratch, *args):
    """Run the script from a scratch copy of its skill, with no network and a scratch home; None on timeout."""
    copy = Path(scratch) / skill.id
    if not copy.exists():
        shutil.copytree(skill.path, copy)
    target = copy / script.relative_to(skill.path)
    unreachable = "http://127.0.0.1:9"
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(Path(scratch) / ".home"),
           "PYTHONPATH": str(SRC), "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8",
           "HTTP_PROXY": unreachable, "HTTPS_PROXY": unreachable, "http_proxy": unreachable,
           "https_proxy": unreachable, "NO_PROXY": "", "no_proxy": ""}
    # The interpreter's own libraries: a shared-library Python (setup-python's, on CI) finds libpython this way.
    env.update({k: os.environ[k] for k in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH") if k in os.environ})
    try:
        return subprocess.run([sys.executable, str(target), *args], cwd=target.parent, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=HELP_TIMEOUT,
                              check=False)
    except subprocess.TimeoutExpired:
        return None


def json_flag(help_text):
    """The flag that asks for JSON, when --help offers both --sample and JSON output (upstream's G9 convention)."""
    text = help_text.lower()
    if not re.search(r"(?<![\w-])--sample(?![\w-])", text):
        return None
    choice = re.search(r"(--(?:format|output))[ =]?\{[^}]*\bjson\b[^}]*\}", text)
    if choice:
        return [choice[1], "json"]
    return ["--json"] if re.search(r"(?<![\w-])--json(?![\w-])", text) else None


def smoke_one(skill, script, scratch):
    """{"help": (ok, detail)}: --help exits 0. Plus {"sample": (ok, detail)} when the help offers --sample and
    JSON output: the sample run prints JSON (a finding may still set the exit code, as upstream allows)."""
    ran = (run_node if script.suffix == ".mjs" else run_script)(skill, script, scratch, "--help")
    if ran is None:
        return {"help": (False, f"no answer within {HELP_TIMEOUT}s")}
    if ran.returncode != 0:
        tail = (ran.stderr or ran.stdout).strip().splitlines()
        return {"help": (False, f"exit {ran.returncode}: {tail[-1] if tail else '(no output)'}")}
    out = {"help": (True, "")}
    flag = json_flag(ran.stdout)
    if flag:
        sample = run_script(skill, script, scratch, "--sample", *flag)
        try:
            json.loads(sample.stdout if sample else "")
            out["sample"] = (True, "")
        except json.JSONDecodeError:
            out["sample"] = (False, "no answer" if sample is None
                             else f"exit {sample.returncode}: output is not JSON")
    return out


def script_key(skill, script):
    return f"{skill.id}/{script.relative_to(skill.path).as_posix()}"


def smoke(jobs=8):
    """{script key: smoke_one result} for every script not excepted, run concurrently."""
    pending = [(s, p) for s, p in scripts() if script_key(s, p) not in HELP_EXCEPTIONS]
    with tempfile.TemporaryDirectory() as scratch:
        for skill in {s.id: s for s, _ in pending}.values():
            shutil.copytree(skill.path, Path(scratch) / skill.id)
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            results = pool.map(lambda item: smoke_one(*item, scratch), pending)
            return {script_key(s, p): r for (s, p), r in zip(pending, results, strict=True)}


# Node scripts run as run_script runs Python ones: from a scratch copy, with a scratch home, the interpreter's
# library path and the dead proxy, which Node's fetch and http honour with NODE_USE_ENV_PROXY.
def node_env(scratch):
    """The environment a Node script runs in here: no network, a scratch home, the interpreter's libraries."""
    unreachable = "http://127.0.0.1:9"
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(Path(scratch) / ".home"), "LANG": "C.UTF-8",
           "HTTP_PROXY": unreachable, "HTTPS_PROXY": unreachable, "http_proxy": unreachable,
           "https_proxy": unreachable, "NO_PROXY": "", "no_proxy": "", "NODE_USE_ENV_PROXY": "1",
           "NODE_OPTIONS": "--disable-warning=UNDICI-EHPA"}  # the proxy agent's "experimental" notice
    env.update({k: os.environ[k] for k in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH") if k in os.environ})
    return env


def _node(argv, cwd, scratch):
    try:
        return subprocess.run([shutil.which("node") or "node", *argv], cwd=cwd, env=node_env(scratch),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=HELP_TIMEOUT,
                              check=False)
    except subprocess.TimeoutExpired:
        return None


def _outcome(ran):
    """(ok, detail): exit 0, or why not."""
    if ran is None:
        return False, f"no answer within {HELP_TIMEOUT}s"
    if ran.returncode != 0:
        tail = (ran.stderr or ran.stdout).strip().splitlines()
        return False, f"exit {ran.returncode}: {tail[-1] if tail else '(no output)'}"
    return True, ""


def _scratch_copy(skill, script, scratch):
    copy = Path(scratch) / skill.id
    if not copy.exists():
        shutil.copytree(skill.path, copy)
    return copy / script.relative_to(skill.path)


def run_node(skill, script, scratch, *args):
    """run_script for a Node script: `node <script> <args>` from a scratch copy of its skill; None on timeout."""
    target = _scratch_copy(skill, script, scratch)
    return _node([str(target), *args], target.parent, scratch)


def node_syntax(script, scratch):
    """`node --check`: the script parses as the ES module it is. Nothing runs."""
    return _outcome(_node(["--check", str(script)], script.parent, scratch))


def node_load(skill, script, scratch):
    """Import the script from a scratch copy, offline: its imports resolve and its top level runs. Its main doesn't:
    the scripts call it only when process.argv[1] names them, and an --eval import leaves that unset."""
    target = _scratch_copy(skill, script, scratch)
    code = f"await import({json.dumps(target.as_uri())});"
    return _outcome(_node(["--input-type=module", "--eval", code], target.parent, scratch))


def node_checks(jobs=8):
    """{script key: {"syntax": (ok, detail), "load": (ok, detail)}} for every Node script, run concurrently."""
    found = [(s, p) for s, p in scripts() if p.suffix == ".mjs"]
    with tempfile.TemporaryDirectory() as scratch:
        for skill in {s.id: s for s, _ in found}.values():
            shutil.copytree(skill.path, Path(scratch) / skill.id)
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            results = pool.map(lambda item: {"syntax": node_syntax(item[1], scratch),
                                             "load": node_load(*item, scratch)}, found)
            return {script_key(s, p): r for (s, p), r in zip(found, results, strict=True)}


# The advisory review checklist (upstream audit_skills.py over write-a-skill's checks), with the harness's 500-line
# SKILL.md budget instead of upstream's 100 and without its noisy synonym heuristic. It reports; it never fails.
TRIGGERS = re.compile(r"\b(?:use|invoke|trigger|apply|run)\s+(?:when|for|before|during|after|while)\b|\btriggers?\b",
                      re.IGNORECASE)
DATED = re.compile(r"\bas\s+of\s+\d{4}\b|\b(?:january|february|march|april|may|june|july|august|september|october|"
                   r"november|december)\s+\d{4}\b", re.IGNORECASE)


def audit(skill):
    text = (skill.path / "SKILL.md").read_text(encoding="utf-8")
    meta = skill.frontmatter() or {}
    nested = [p for p in (skill.path / "references").rglob("*.md") if p.parent != skill.path / "references"] \
        if (skill.path / "references").is_dir() else []
    return {
        "description names when to use it": bool(TRIGGERS.search(str(meta.get("description", "")))),
        "SKILL.md within 500 lines": len(text.splitlines()) <= 500,
        "no dated claims in SKILL.md": not DATED.search(text),
        "at least one concrete example": text.count("```") >= 2,
        "references one level deep": not nested,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("check", "smoke", "audit"))
    args = parser.parse_args(argv)
    if args.command == "check":
        findings = {"(libraries)": check_layout()}
        findings |= {s.id: check(s) for s in skills()}
        for name, errors in findings.items():
            for error in errors:
                print(f"{name}: {error}")
        total = sum(map(len, findings.values()))
        print(f"{len(skills())} skills in {len(libraries())} libraries; {total} findings")
        return 1 if total else 0
    if args.command == "smoke":
        results, node = smoke(), node_checks()
        failed = [(key, run, detail) for checks in (results, node) for key, runs in sorted(checks.items())
                  for run, (ok, detail) in runs.items() if not ok]
        for key, run, detail in failed:
            print(f"FAIL {key} ({run}): {detail}")
        for key, reason in sorted(HELP_EXCEPTIONS.items()):
            print(f"EXCEPTED {key}: {reason}")
        samples = sum("sample" in runs for runs in results.values())
        print(f"{len(results)} scripts run with --help, {samples} also with --sample and JSON output; "
              f"{len(node)} Node scripts parsed and imported; {len(failed)} failed")
        return 1 if failed else 0
    by_library, rules = defaultdict(Counter), Counter()
    for skill in skills():
        report = audit(skill)
        missed = [rule for rule, ok in report.items() if not ok]
        rules.update(missed)
        by_library[skill.library or skill.name]["passed" if not missed else "flagged"] += 1
        if missed:
            print(f"{skill.id}: {'; '.join(missed)}")
    print()
    for library, counts in sorted(by_library.items()):
        print(f"{library}: {counts['passed']} pass all checks, {counts['flagged']} flagged")
    for rule, count in rules.most_common():
        print(f"  {count:3d}  {rule}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
