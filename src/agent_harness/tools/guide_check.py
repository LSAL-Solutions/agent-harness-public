"""`check_guide`, the tool the al-guide-create skill brings (`skills/axis-learning/al-guide-create`, shown once a model
reads the skill: `tools.skill_tools`): Axis Learning's own guide checks, run on the guide a model has written, in this
process. It has no files, no shell and no sandbox, and keeps nothing between calls.

The checks below are copied unchanged from LSAL-Solutions/axis-study
`backend/src/axis/models/guide_check.py` (bdf7d60): change the two together. Axis runs the same checks on the guide it
gets back and sends the model what they find, so this lets the model fix it first.

Checking a guide a model wrote before anyone sees it. The app's reader (StudyGuide.fromJson and validate in
lib/model/guide.dart) is the contract; this mirrors what it refuses, plus the type slips a model makes that the app
would trip over (a number where text goes, text where a number goes). `tidy_guide` fixes what can be fixed without
guessing; `guide_problems` lists the rest, as sentences the model can act on."""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from typing import Any

PART_TYPES = ("text", "list", "choice", "check", "number", "fill", "pick", "table", "draw", "note", "spell", "map",
              "chart", "graph", "numberline")
BUILT_IN_MAPS = ("us-states", "world", "continents", "counties-nc")  # kMaps in lib/model/guide.dart
SECTION_KINDS = ("learn", "practice", "show")  # a section's optional kind (axis.guides.SectionKind)

_GUIDE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
TEXT_FIELDS = {"label", "prompt", "style", "tone", "hint", "key", "from", "background", "mode", "map", "colorBy",
               "chart", "xLabel", "yLabel"}
NUMBER_FIELDS = {"min", "max", "step"}
INT_FIELDS = {"lines", "count", "ticks"}
LIST_FIELDS = ("options", "columns", "focus", "highlight", "colors", "words", "legend", "data", "marks", "points",
               "rows", "stamps")


def _text(v: Any) -> str:
    """A value as the app's Dart `'$v'` writes it (true, not True)."""
    return ("true" if v else "false") if isinstance(v, bool) else str(v)


def _number(v: Any) -> int | float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        return v
    if isinstance(v, str):
        for parse in (int, float):
            try:
                return parse(v.strip())
            except ValueError:
                pass
    return None


def tidy_guide(guide: dict[str, Any]) -> dict[str, Any]:
    """Fixes what can be fixed without guessing: ids missing or repeated, numbers written as text and text written as
    numbers, answer keys written as lists, and fields only a grown-up's app writes. Returns a new dict."""
    out = copy.deepcopy(guide)
    out.pop("approvedAt", None)
    out.pop("archivedAt", None)
    for f in ("title", "subtitle", "subject", "source"):
        if out.get(f) is not None and not isinstance(out[f], str):
            out[f] = _text(out[f])
    if isinstance(out.get("directions"), str):
        out["directions"] = [out["directions"]]
    part_ids: set[str] = set()
    question_ids: set[str] = set()
    sections = []
    si = qn = 0
    for section in out["sections"] if isinstance(out.get("sections"), list) else []:
        if not isinstance(section, dict):
            continue
        si += 1
        s = dict(section)
        s["id"] = s["id"] if isinstance(s.get("id"), str) and s["id"] else f"s{si}"
        for f in ("kicker", "title", "note"):
            if s.get(f) is not None and not isinstance(s[f], str):
                s[f] = _text(s[f])
        if s.get("kind") is not None:  # optional, and read from the layout when it's missing: drop one it can't be
            kind = str(s["kind"]).strip().lower()
            if kind in SECTION_KINDS:
                s["kind"] = kind
            else:
                s.pop("kind")
        questions = []
        for question in s["questions"] if isinstance(s.get("questions"), list) else []:
            if not isinstance(question, dict):
                continue
            qn += 1
            q = dict(question)
            qid = q["id"] if isinstance(q.get("id"), str) and q["id"] else f"q{qn}"
            while qid in question_ids:
                qid = f"{qid}-{qn}"
            question_ids.add(qid)
            q["id"] = qid
            for f in ("number", "title", "intro"):
                if q.get(f) is not None and not isinstance(q[f], str):
                    q[f] = _text(q[f])
            if isinstance(q.get("images"), str):
                q["images"] = [q["images"]]
            parts = []
            for pi, part in enumerate(p for p in (q["parts"] if isinstance(q.get("parts"), list) else [])
                                      if isinstance(p, dict)):
                p = dict(part)
                pid = p["id"] if isinstance(p.get("id"), str) and p["id"] else f"{qid}.{chr(0x61 + pi % 26)}"
                while pid in part_ids:
                    pid = f"{pid}-2"
                part_ids.add(pid)
                p["id"] = pid
                _tidy_part(p)
                parts.append(p)
            q["parts"] = parts
            questions.append(q)
        s["questions"] = questions
        sections.append(s)
    out["sections"] = sections
    return out


def _maps(part: dict[str, Any], f: str, fix: Callable[[dict[str, Any], int], dict[str, Any]]) -> list[dict[str, Any]]:
    items = part[f] if isinstance(part.get(f), list) else []
    return [fix(dict(e), i) for i, e in enumerate(items) if isinstance(e, dict)]


def _optional_text(v: Any) -> str | None:
    return None if v is None else _text(v)


def _tidy_part(p: dict[str, Any]) -> None:
    if isinstance(p.get("type"), str):
        p["type"] = p["type"].strip().lower()
    key = p.get("key")
    if isinstance(key, list):
        p["key"] = ", ".join(_text(e) for e in key)
    elif key is not None and not isinstance(key, str):
        p["key"] = _text(key)
    for f in TEXT_FIELDS - {"key"}:
        if isinstance(p.get(f), int | float | bool):
            p[f] = _text(p[f])
    if p.get("prompt") is None:
        p["prompt"] = ""
    for f in NUMBER_FIELDS | INT_FIELDS:
        if isinstance(p.get(f), str) and (n := _number(p[f])) is not None:
            p[f] = n
    for f in INT_FIELDS:
        if isinstance(p.get(f), float) and p[f].is_integer():
            p[f] = int(p[f])
    for f in ("options", "columns", "focus", "highlight", "colors"):
        if isinstance(p.get(f), list):
            p[f] = [_text(e) for e in p[f]]
    for f in ("labels", "fractions", "connect"):
        if isinstance(p.get(f), str):
            p[f] = p[f] == "true"
    if isinstance(p.get("rows"), list):
        def row(r: dict[str, Any], i: int) -> dict[str, Any]:
            cells = []
            for c in r["cells"] if isinstance(r.get("cells"), list) else []:
                if isinstance(c, dict):
                    cell = dict(c)
                    for f in ("text", "input"):
                        if c.get(f) is not None:
                            cell[f] = _text(c[f])
                    cells.append(cell)
                else:
                    cells.append({"text": _optional_text(c) or ""})
            return {**r, "id": r["id"] if isinstance(r.get("id"), str) else f"r{i + 1}", "cells": cells}
        p["rows"] = _maps(p, "rows", row)
    for f in ("data", "marks"):
        if isinstance(p.get(f), list):
            p[f] = _maps(p, f, lambda d, _: {**d, "label": _optional_text(d.get("label")) or "",
                                             "value": _number(d.get("value"))})
    if isinstance(p.get("points"), list):
        p["points"] = _maps(p, "points", lambda pt, _: {
            **pt, "x": _number(pt.get("x")), "y": _number(pt.get("y")),
            **({"label": _text(pt["label"])} if pt.get("label") is not None else {})})
    if isinstance(p.get("legend"), list):
        p["legend"] = _maps(p, "legend", lambda entry, _: {
            "label": _optional_text(entry.get("label")) or "",
            **({"color": entry["color"]} if isinstance(entry.get("color"), str) else {})})
    if isinstance(p.get("stamps"), list):
        p["stamps"] = _maps(p, "stamps", lambda s, i: {
            "id": s["id"] if isinstance(s.get("id"), str) else f"s{i + 1}",
            "shape": _optional_text(s.get("shape")) or "dot", "label": _optional_text(s.get("label")) or ""})


def guide_problems(guide: dict[str, Any]) -> list[str]:
    """What the app would refuse or trip over. Empty when the guide is fine."""
    problems = []
    gid = guide.get("id")
    if not isinstance(gid, str) or not _GUIDE_ID.fullmatch(gid):
        problems.append('"id" must be lowercase letters, digits and dashes')
    title = guide.get("title")
    if not isinstance(title, str) or not title.strip():
        problems.append('the guide needs a "title"')
    images = {str(k) for k in guide["images"]} if isinstance(guide.get("images"), dict) else set()
    if guide.get("directions") is not None and not isinstance(guide["directions"], list):
        problems.append('"directions" must be a list of strings')
    sections = guide.get("sections")
    if not isinstance(sections, list) or not sections:
        problems.append('the guide needs "sections" with questions')
        return problems
    parts: dict[str, dict[str, Any]] = {}
    questions = 0
    for s in sections:
        if not isinstance(s, dict) or not isinstance(s.get("questions"), list):
            problems.append('every section needs a "questions" list')
            continue
        if s.get("kind") is not None and s["kind"] not in SECTION_KINDS:
            problems.append(f'section "{s.get("id")}": "kind" must be {", ".join(SECTION_KINDS)}')
        for q in s["questions"]:
            if not isinstance(q, dict) or not isinstance(q.get("id"), str):
                problems.append('every question needs an "id"')
                continue
            questions += 1
            qid = q["id"]
            if not isinstance(q.get("parts"), list) or not q["parts"]:
                problems.append(f'question "{qid}" has no parts')
            for img in q["images"] if isinstance(q.get("images"), list) else []:
                if str(img) not in images:
                    problems.append(f'question "{qid}" uses image "{img}", which isn\'t in "images"')
            for raw in q["parts"] if isinstance(q.get("parts"), list) else []:
                if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
                    problems.append(f'every part of question "{qid}" needs an "id"')
                    continue
                if raw["id"] in parts:
                    problems.append(f'part id "{raw["id"]}" is used twice')
                parts[raw["id"]] = raw
    if questions == 0:
        problems.append("the guide has no questions")
    for part in parts.values():
        problems.extend(_part_problems(part, parts, images))
    return problems


def _part_problems(p: dict[str, Any], parts: dict[str, dict[str, Any]], images: set[str]) -> list[str]:
    pid, kind = p.get("id"), p.get("type")
    if kind not in PART_TYPES:
        return [f'part "{pid}" has type "{kind}"; use one of {", ".join(PART_TYPES)}']
    out = []
    for f in sorted(TEXT_FIELDS):
        if p.get(f) is not None and not isinstance(p[f], str):
            out.append(f'part "{pid}": "{f}" must be text')
    for f in sorted(NUMBER_FIELDS | INT_FIELDS):
        if p.get(f) is not None and (isinstance(p[f], bool) or not isinstance(p[f], int | float)):
            out.append(f'part "{pid}": "{f}" must be a number')
    for f in LIST_FIELDS:
        if p.get(f) is not None and not isinstance(p[f], list):
            out.append(f'part "{pid}": "{f}" must be a list')
    if out:
        return out

    def maps(f: str) -> list[dict[str, Any]]:
        return [e for e in p.get(f) or [] if isinstance(e, dict)]

    def num(v: Any) -> bool:
        return isinstance(v, int | float) and not isinstance(v, bool)

    prompt = p.get("prompt") or ""
    if kind == "choice" and not p.get("options"):
        out.append(f'choice part "{pid}" needs "options"')
    elif kind == "fill" and "{{blank}}" not in prompt:
        out.append(f'fill part "{pid}" needs {{{{blank}}}} in its prompt for each gap')
    elif kind == "pick" and (parts.get(p.get("from")) or {}).get("type") != "list":
        out.append(f'pick part "{pid}" needs "from": the id of a list part')
    elif kind == "draw":
        bg = p.get("background")
        if bg is not None and bg not in ("compass", "grid", "blank") and bg not in images:
            out.append(f'draw part "{pid}": "background" must be compass, grid, blank or an image id')
    elif kind == "table":
        for r in maps("rows"):
            if not isinstance(r.get("id"), str) or not isinstance(r.get("cells"), list):
                out.append(f'table part "{pid}": every row needs an "id" and "cells"')
    elif kind == "spell":
        words = p.get("words") or []
        if not words or any(not str((w.get("word") if isinstance(w, dict) else w) or "").strip() for w in words):
            out.append(f'spell part "{pid}" needs "words": [{{"word", "sentence"}}]')
    elif kind == "map":
        if p.get("map") not in BUILT_IN_MAPS and p.get("map") not in images:
            out.append(f'map part "{pid}" uses map "{p.get("map")}"; use {", ".join(BUILT_IN_MAPS)}')
        if p.get("colorBy") is not None and p["colorBy"] != "group":
            out.append(f'map part "{pid}": "colorBy" can only be "group"')
    elif kind == "chart":
        if p.get("chart") not in ("bar", "line", "pie"):
            out.append(f'chart part "{pid}": "chart" must be bar, line or pie')
        data = maps("data")
        if not data or any(not num(d.get("value")) or d["value"] < 0 for d in data):
            out.append(f'chart part "{pid}" needs "data": [{{"label", "value"}}] with numbers 0 or more')
    elif kind == "graph":
        def span(r: Any) -> bool:
            return (isinstance(r, list) and len(r) == 2 and all(num(e) for e in r) and r[0] < r[1]
                    and r[1] - r[0] <= 40)
        if not span(p.get("x", [0, 10])) or not span(p.get("y", [0, 10])):
            out.append(f'graph part "{pid}" needs "x" and "y": [low, high], at most 40 apart')
        for pt in maps("points"):
            if not num(pt.get("x")) or not num(pt.get("y")):
                out.append(f'graph part "{pid}": every point needs number "x" and "y"')
    elif kind == "numberline":
        lo, hi = p.get("min", 0), p.get("max", 10)
        step, ticks = p.get("step", 1), p.get("ticks", 1)
        if lo >= hi or step <= 0 or (hi - lo) / step > 40 or ticks < 1 or ticks > 20:
            out.append(f'number line "{pid}" needs "min" below "max", a "step", and at most 40 steps')
        for m in maps("marks"):
            if not num(m.get("value")):
                out.append(f'number line "{pid}": every mark needs a number "value"')
    return out


def check_guide_tool():
    """`check_guide(guide)` as a tool: the guide tidied the way Axis tidies it, and each problem left as a sentence."""
    from langchain.tools import tool

    @tool
    def check_guide(guide: dict) -> str:
        """Check a study guide (the axis.study-guide/v1 JSON object you have written) with Axis Learning's own rules,
        before you answer with it. Returns `No problems.`, or each problem as a sentence to fix; fix them all and
        check again."""
        if not isinstance(guide, dict):
            return "A guide is one JSON object."
        problems = guide_problems(tidy_guide(guide))
        return "No problems." if not problems else "\n".join(f"- {problem}" for problem in problems)

    check_guide.metadata = {"harness": {"effect": "read"}}
    return check_guide

