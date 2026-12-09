"""skill_used: whether the run read the example's skill, against `should_use_skill`.

A stock code evaluator of the skill-corpus workflow: `skill_eval_examples` writes it beside each library's
dataset.json, and `langsmith_code_evaluator` uploads it. It is also the template for any other evaluator: one
`perform_eval(run, example)` at the top level, the standard library only, `run` and `example` read either as dicts
(LangSmith hands an uploaded evaluator dicts) or as objects (a local run), and one feedback value returned:
`{"score": <0 to 1>, "comment": <why>}`.

The run's outputs are `{"answer", "tool_calls", "skills_read", "errors"}`: `skills_read` is each SKILL.md path the
run read with read_file. The example's outputs name the skill (`<library>/<skill>`) and `should_use_skill`.
"""


def _get(record, key, default=None):
    if isinstance(record, dict):
        return record.get(key, default)
    return getattr(record, key, default)


def _read(paths, skill):
    """Whether one of `paths` is the skill's SKILL.md: /skills/<library>/<skill>/SKILL.md, NVIDIA's under
    /skills/nvidia/skills/<skill>/, a capability's own (knowledge, tensors) at /skills/<skill>/SKILL.md."""
    library, _, name = skill.partition("/")
    for path in paths or ():
        parts = [p for p in str(path).split("/") if p]
        if len(parts) >= 2 and parts[-1] == "SKILL.md" and parts[-2] == (name or library) and library in parts[:-1]:
            return True
    return False


def perform_eval(run, example):
    expected = _get(example, "outputs") or {}
    skill = _get(expected, "skill") or ""
    should = bool(_get(expected, "should_use_skill", True))
    if not skill:
        return {"score": 0, "comment": "the example names no skill"}
    paths = list(_get(_get(run, "outputs") or {}, "skills_read") or [])
    read = _read(paths, skill)
    if read == should:
        return {"score": 1, "comment": f"{skill} {'read' if read else 'left alone'}, as it should be"}
    if should:
        return {"score": 0, "comment": f"{skill} should have been used; the run read {paths or 'no skill'}"}
    return {"score": 0, "comment": f"{skill} is a near miss here, and the run read it"}
