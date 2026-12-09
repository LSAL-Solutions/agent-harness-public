"""Run the suite against a disposable localhost PostgreSQL test container.

Uses an already-present postgres:17 image. The new container is owned by this
invocation, bound only to loopback, and stopped by its returned container ID.
No existing database, model runtime, container or source tree is modified.
"""

import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import uuid


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    image = subprocess.check_output(
        ["docker", "image", "inspect", "postgres:17", "--format", "{{.Id}}"], text=True).strip()
    name = f"agent-harness-backend-test-{uuid.uuid4().hex[:12]}"
    password = secrets.token_hex(24)
    environment = dict(os.environ, POSTGRES_PASSWORD=password)
    container = subprocess.check_output([
        "docker", "run", "--detach", "--rm", "--name", name,
        "--label", "agent-harness.test=backend-conformance", "--memory", "256m",
        "--cpus", "1", "--pids-limit", "128", "--publish", "127.0.0.1::5432",
        "--tmpfs", "/var/lib/postgresql/data:rw,size=192m,mode=0700",
        "--env", "POSTGRES_PASSWORD", "--env", "POSTGRES_USER=agent_harness_test",
        "--env", "POSTGRES_DB=agent_harness_test", image,
        "-c", "shared_buffers=16MB", "-c", "max_connections=20", "-c", "jit=off",
    ], env=environment, text=True).strip()
    arguments = sys.argv[1:]
    try:
        deadline = time.monotonic() + 40
        while True:
            ready = subprocess.run(["docker", "exec", container, "pg_isready", "-U", "agent_harness_test"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            if ready.returncode == 0:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("test PostgreSQL did not become ready")
            time.sleep(0.25)
        binding = json.loads(subprocess.check_output([
            "docker", "inspect", container, "--format", "{{json .NetworkSettings.Ports}}",
        ], text=True))["5432/tcp"][0]
        dsn = f"host=127.0.0.1 port={binding['HostPort']} dbname=agent_harness_test user=agent_harness_test password={password}"
        environment = dict(os.environ, HARNESS_TEST_POSTGRES_DSN=dsn)
        version = subprocess.check_output(
            ["docker", "exec", container, "postgres", "--version"], text=True).strip()
        print(json.dumps({"postgres": version, "image_id": image, "temporary_database": True}), flush=True)
        return subprocess.run([sys.executable, "-m", "pytest", *arguments],
                              cwd=root, env=environment).returncode
    finally:
        subprocess.run(["docker", "stop", "--time", "5", container],
                       stdout=subprocess.DEVNULL, check=True)


if __name__ == "__main__":
    raise SystemExit(main())
