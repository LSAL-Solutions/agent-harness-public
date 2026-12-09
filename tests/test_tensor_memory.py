"""Resource admission checks runnable without TensorStore or model services."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import time
import unittest

SPEC = importlib.util.spec_from_file_location("tested_tensor_memory", Path(__file__).resolve().parents[1] / "src/agent_harness/backend/tensor_memory.py")
memory = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = memory
SPEC.loader.exec_module(memory)


def snapshot(available=900, capacity=1000):
    return {"available_bytes": available, "capacity_bytes": capacity, "scopes": [], "device": "cpu"}


class MemoryTests(unittest.TestCase):
    def guard(self, probe=lambda: snapshot(), cap=500):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return memory.MemoryGuard(memory.MemoryPolicy(100, .2, cap), probe, Path(folder.name) / "lock")

    def test_absolute_and_fractional_reserve_and_cap_cannot_be_overrun(self):
        g = self.guard()
        self.assertEqual(g.assess(500)["verdict"], "safe")
        self.assertEqual(g.assess(501)["verdict"], "unsafe")
        self.assertEqual(self.guard(lambda: snapshot(400)).assess(201)["verdict"], "unsafe")
        self.assertEqual(self.guard(lambda: snapshot(300, 400)).assess(201)["floor_bytes"], 100)

    def test_safe_plan_is_rechecked_after_resources_fall(self):
        readings = iter([snapshot(), snapshot(250)])
        g = self.guard(lambda: next(readings))
        self.assertEqual(g.assess(200)["verdict"], "safe")
        with self.assertRaisesRegex(memory.AllocationDenied, "reserve"):
            with g.reserve(200):
                self.fail("Unsafe calculation entered execution")

    def test_unknown_resources_fail_closed(self):
        def missing():
            raise OSError("unreadable")
        g = self.guard(missing)
        self.assertEqual(g.assess(1)["verdict"], "unsafe")
        with self.assertRaises(memory.AllocationDenied):
            with g.reserve(1):
                self.fail("Unknown resource calculation executed")

    def test_reservation_serializes_different_backends_and_releases_on_failure(self):
        a, b = self.guard(), self.guard()
        with self.assertRaisesRegex(RuntimeError, "test failure"):
            with a.reserve(200):
                with self.assertRaisesRegex(memory.AllocationDenied, "reservation"):
                    with b.reserve(1):
                        self.fail("Concurrent calculation entered")
                raise RuntimeError("test failure")
        with b.reserve(200):
            b.require(200)

    def test_a_calculation_waits_for_the_reservation_another_thread_holds(self):
        """Four `tensor_stats` in one turn: they run one after another, none refused while another is working."""
        import threading
        import time
        g, order = self.guard(), []
        entered, release = threading.Event(), threading.Event()

        def holder():
            with g.reserve(200):
                order.append("first in")
                entered.set()
                release.wait(5)
            order.append("first out")

        def waiter():
            entered.wait(5)
            with g.reserve(200):
                order.append("second in")

        first, second = threading.Thread(target=holder), threading.Thread(target=waiter)
        first.start()
        second.start()
        entered.wait(5)
        time.sleep(0.1)
        self.assertEqual(order, ["first in"])           # the second is waiting, not refused
        release.set()
        first.join(5)
        second.join(5)
        self.assertEqual(order, ["first in", "first out", "second in"])

    def test_a_wait_that_runs_out_is_a_refusal_and_a_calculation_never_waits_for_itself(self):
        import threading
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        quick = memory.MemoryGuard(memory.MemoryPolicy(100, .2, 500, wait_seconds=0.1), lambda: snapshot(),
                                   Path(folder.name) / "lock")
        held, release, refused = threading.Event(), threading.Event(), []

        def holder():
            with quick.reserve(200):
                held.set()
                release.wait(5)

        thread = threading.Thread(target=holder)
        thread.start()
        held.wait(5)
        try:
            with quick.reserve(1):
                self.fail("entered while another thread held the reservation")
        except memory.AllocationDenied as denied:
            refused.append(str(denied))
        release.set()
        thread.join(5)
        self.assertEqual(refused, ["Another tensor calculation holds the memory reservation"])
        slow = self.guard()                                   # a calculation inside one: refused at once, not after 30 s
        with slow.reserve(200):
            started = time.monotonic()
            with self.assertRaisesRegex(memory.AllocationDenied, "reservation"):
                with slow.reserve(1):
                    self.fail("a calculation inside a calculation")
            self.assertLess(time.monotonic() - started, 5)

    def test_cross_process_file_reservation_is_also_enforced(self):
        import fcntl
        g = self.guard()
        with g.lock_path.open("a") as held:
            fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(memory.AllocationDenied, "busy"):
                with g.reserve(200):
                    self.fail("File reservation ignored")

    def test_live_checks_stop_falling_headroom_and_unplanned_reads(self):
        available = [900]
        g = self.guard(lambda: snapshot(available[0]))
        with self.assertRaisesRegex(memory.AllocationDenied, "active"):
            g.require(1)
        with g.reserve(200):
            with self.assertRaisesRegex(memory.AllocationDenied, "exceeds"):
                g.require(201)
        with self.assertRaisesRegex(memory.AllocationDenied, "reserve"):
            with g.reserve(200):
                available[0] = 150
                g.checkpoint(remaining=0)
        available[0] = 900
        with g.reserve(1):
            pass

    def test_snapshot_respects_visible_parent_limits_and_pressure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            proc, mount = root / "proc", root / "cgroup"
            (proc / "self").mkdir(parents=True)
            leaf = mount / "parent/worker"
            leaf.mkdir(parents=True)
            (proc / "meminfo").write_text("MemTotal: 8192 kB\nMemAvailable: 7168 kB\n")
            (proc / "self/cgroup").write_text("0::/parent/worker\n")
            (proc / "self/mountinfo").write_text(f"1 0 0:1 / {mount} rw - cgroup2 cgroup rw\n")
            for scope, limit, high, used in [(mount, "max", "max", 0), (mount / "parent", 6000, 4000, 2500), (leaf, 5000, "max", 1000)]:
                for name, value in [("memory.max", limit), ("memory.high", high), ("memory.current", used)]:
                    (scope / name).write_text(str(value))
            observed = memory.memory_snapshot(proc)
            self.assertEqual(observed["capacity_bytes"], 4000)
            self.assertEqual(observed["available_bytes"], 1500)
            (mount / "parent/memory.current").unlink()
            with self.assertRaises(OSError):
                memory.memory_snapshot(proc)

    def test_namespace_mount_maps_current_group_and_v1_limits(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            proc, mount = root / "proc", root / "group"
            (proc / "self").mkdir(parents=True)
            mount.mkdir()
            (proc / "meminfo").write_text("MemTotal: 8192 kB\nMemAvailable: 7168 kB\n")
            (proc / "self/cgroup").write_text("0::/\n")
            (proc / "self/mountinfo").write_text(f"1 0 0:1 /host/container {mount} rw - cgroup2 cgroup rw\n")
            for name, value in [("memory.max", 5000), ("memory.high", "max"), ("memory.current", 1200)]:
                (mount / name).write_text(str(value))
            self.assertEqual(memory.memory_snapshot(proc)["available_bytes"], 3800)
            (proc / "self/cgroup").write_text("2:memory:/\n")
            (proc / "self/mountinfo").write_text(f"1 0 0:1 /host/container {mount} rw - cgroup cgroup rw,memory\n")
            for name, value in [("memory.limit_in_bytes", 4000), ("memory.soft_limit_in_bytes", 0), ("memory.usage_in_bytes", 1500)]:
                (mount / name).write_text(str(value))
            self.assertEqual(memory.memory_snapshot(proc)["available_bytes"], 2500)


if __name__ == "__main__":
    unittest.main()
