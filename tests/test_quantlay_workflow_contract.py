"""Workflow/profile wiring checks runnable without model services or Deep Agents.

Run directly with Python (PyYAML is the workflow parser's dependency), or through pytest.
The existing test_workflows/test_platform_profiles suites exercise the real builder/middleware.
"""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / "src" / "agent_harness"
spec = importlib.util.spec_from_file_location("report_workflow_parser", ROOT / "backend" / "workflows.py")
parser = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = parser
spec.loader.exec_module(parser)


class QuantlayWorkflowContract(unittest.TestCase):
    def test_the_report_writer_is_one_agent_that_has_the_workflow_and_publishes(self):
        group = json.loads((ROOT / "agent_profiles" / "profiles.json").read_text())["quantlay-research"]
        (agent,) = group["agents"]                      # one agent: no team, no members, no rubric
        self.assertEqual(agent["agent_id"], parser.load("quantlay-game-report").agent)
        self.assertNotIn("members", agent)
        self.assertNotIn("middleware", agent)                        # no rubric, nothing to switch off
        self.assertNotEqual(group["audience"], "reader")
        self.assertIn("workflows", agent["memory"])
        self.assertIn("tensors", agent["memory"])
        self.assertIn("harness.publish", agent["tools"])
        self.assertIn("mcp.searxng.*", agent["tools"])             # web search is SearXNG's alone: Tavily's plan is spent
        self.assertNotIn("mcp.tavily.*", agent["tools"])
        self.assertTrue((ROOT / "agent_profiles" / "prompts" / f'{agent["agent_id"]}.md').is_file())
        for file in ("contexts/quantlay-research.md", "memory/quantlay-research.md"):
            self.assertTrue((ROOT / "agent_profiles" / file).is_file())

    def test_workflow_loads_through_the_existing_parser_and_delivery_is_explicit(self):
        flow = parser.load("quantlay-game-report")
        self.assertGreaterEqual(len(flow.todos), 5)
        self.assertIsNone(flow.rubric)                  # nothing grades the report but the datastore's contract
        self.assertEqual(flow.publish, {"target": "quantlay-reports", "function": "writer.publish_game_report"})
        for contract in ("QuantlayResearchReadyV1", "QuantlayResearchReportV2", "publish_report", "given_count",
                         "share_given", "mediaSearch", "chartsUnavailableReason", "rights",
                         "turning_point", "tensor_view", "tensor_calculate"):
            self.assertIn(contract, flow.instructions)
        for gone in ("start_async_task", "check_async_task", "review.taskIds", "quantlay-report-reviewer"):
            self.assertNotIn(gone, flow.instructions)


if __name__ == "__main__":
    unittest.main()
