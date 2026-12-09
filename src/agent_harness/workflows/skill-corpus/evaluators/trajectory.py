"""trajectory: whether the run's tool calls follow the example's `expected_trajectory`, in order.

A stock code evaluator of the skill-corpus workflow, written beside each library's dataset.json by
`skill_eval_examples` (see skill_used.py for the contract every evaluator keeps). The expected calls must appear in
the run's `tool_calls` in that order; other calls may come between them. An example without an
`expected_trajectory` scores nothing (`None`), so only trajectory examples count.
"""


def _get(record, key, default=None):
    if isinstance(record, dict):
        return record.get(key, default)
    return getattr(record, key, default)


def perform_eval(run, example):
    expected = list(_get(_get(example, "outputs") or {}, "expected_trajectory") or [])
    if not expected:
        return {"score": None, "comment": "no expected trajectory"}
    calls = list(_get(_get(run, "outputs") or {}, "tool_calls") or [])
    at = 0
    for call in calls:
        if at < len(expected) and call == expected[at]:
            at += 1
    if at == len(expected):
        return {"score": 1, "comment": f"followed {expected}"}
    return {"score": at / len(expected),
            "comment": f"stopped after {expected[:at] or 'none'} of {expected}; the run called {calls[:40]}"}
