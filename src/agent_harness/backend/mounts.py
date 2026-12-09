"""What each path prefix is backed by, and what it allows.

The table hands its backends to `CompositeBackend` as routes and keeps the policy beside them. A mount is
writable unless marked read-only; `delete` is allowed only where a mount says so, which by default is the
default mount (the sandbox's own filesystem), so a durable mount never loses a file a commit may cite.
"""

from dataclasses import dataclass

from deepagents.backends.protocol import BackendProtocol


@dataclass(frozen=True)
class Mount:
    backend: BackendProtocol
    writable: bool = True
    deletable: bool = False


class MountTable:
    def __init__(self, default, routes=None):
        self.default = default if isinstance(default, Mount) else Mount(default, deletable=True)
        self.mounts = {}
        for prefix, mount in (routes or {}).items():
            if (not isinstance(prefix, str) or not prefix.startswith("/") or not prefix.endswith("/")
                    or prefix == "/" or "//" in prefix or any(p in {".", ".."} for p in prefix.split("/"))):
                raise ValueError(f"mount prefix must look like /name/: {prefix!r}")
            self.mounts[prefix] = mount if isinstance(mount, Mount) else Mount(mount)

    def routes(self):
        return {prefix: mount.backend for prefix, mount in self.mounts.items()}

    def mount(self, prefix):
        """The mount a routed prefix belongs to; None is the default mount."""
        return self.default if prefix is None else self.mounts[prefix]
