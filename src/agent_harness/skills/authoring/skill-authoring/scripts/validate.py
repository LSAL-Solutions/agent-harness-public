"""Validate an exported skill directory. Requires agent-harness[deepagents]. Does not execute its scripts."""

import argparse
import json
from pathlib import Path

from deepagents.backends.filesystem import FilesystemBackend

from agent_harness.skill_authoring import inspect_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if not directory.is_dir():
        parser.error("directory must name an existing skill folder")
    backend = FilesystemBackend(root_dir=directory.parent, virtual_mode=True)
    try:
        report, _ = inspect_bundle(backend, "/" + directory.name, ("/",))
    except ValueError as exc:
        report = {"valid": False, "errors": [str(exc)]}
    print(json.dumps(report, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
