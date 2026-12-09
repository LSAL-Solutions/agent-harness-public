import subprocess
import sys
from pathlib import Path


def test_typed_contract_and_cells_import_with_site_packages_disabled():
    source = str(Path(__file__).resolve().parents[1] / "src")
    script = """
import sys
sys.path.insert(0, sys.argv[1])
import agent_harness.typed.contract
import agent_harness.typed.cells
assert not any(name.split('.')[0] in {'tensorrt_llm', 'torch', 'vllm', 'fastapi', 'langgraph', 'deepagents', 'psycopg'} for name in sys.modules)
print('stdlib-only imports passed')
"""
    completed = subprocess.run([sys.executable, "-S", "-c", script, source],
                               check=True, capture_output=True, text=True)
    assert "stdlib-only imports passed" in completed.stdout
