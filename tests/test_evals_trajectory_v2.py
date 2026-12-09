"""ask-trajectory-v2 (evals/datasets/ask-trajectory-v2/): ask-trajectory@1 on the corpus the agent server serves. The rule that
keeps a v1 row, the counts it leaves, that no held-out row was edited, that every kept row is true of the served snapshot, the
snapshot itself (the image's /corpus and /docs-corpus, as the Job resume-library loads them) and the spec that re-registers the
study on it. The held-out rows are compared and counted here and never shown: an assertion's message is a count, not a row."""

import hashlib
import json
import re

import pytest

from evals_support import EVALS, ROOT, load, manifest, rows

yaml = pytest.importorskip("yaml")

AT = load("evals/datasets/ask_trajectory.py", "datasets_ask_trajectory_for_v2")
V2 = load("evals/datasets/ask_trajectory_v2.py", "datasets_ask_trajectory_v2")
NAME, V1 = "ask-trajectory-v2", "ask-trajectory"
KINDS = ("single_fact", "what_changed", "multi_step", "turnover_trap")
DEV = {"single_fact": 8, "what_changed": 6, "multi_step": 6, "turnover_trap": 8}
HELDOUT = {"single_fact": 10, "what_changed": 23, "multi_step": 25, "turnover_trap": 7}
DIGEST = "sha256:54738bda4a589ebe50ffad14e6f7812201dece01ea913cc4088d8f45c8537ddc"
SNAPSHOTS = {"resume": EVALS / "corpora" / "resume-54738bda4a58", "resume-docs": EVALS / "corpora" / "resume-docs-54738bda4a58"}
FOUND = AT.corpus(V2.LIBRARIES)


def kinds(found, split):
    return {k: sum(r["split"] == split and r["kind"] == k for r in found) for k in KINDS}


# ---- the snapshot: what the server serves ----

@pytest.mark.parametrize("name", SNAPSHOTS)
def test_each_snapshot_is_the_image_copy_its_source_file_hashes_and_the_image_is_the_pinned_one(name):
    root = SNAPSHOTS[name]
    source = json.loads((EVALS / "corpora" / f"{root.name}.SOURCE.json").read_text(encoding="utf-8"))
    on_disk = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}
    assert on_disk == source["files"]
    assert source["image"] == f"registry.local:5000/personal/resume-corpus@{DIGEST}" == V2.IMAGE
    assert source["library"] == name and source["mount"] == f"/library/{name}/" and source["commit"] == "e20d5612c521453a1feda14c9be59ee8b889d9bb"
    assert {p for p in on_disk if not p.endswith(".md")} <= {"manifest.yaml", "SOURCES.json", "SYNC_REPORT.json"}


def test_the_served_docs_leave_out_the_private_plans_and_the_eval_snapshot_copies():
    docs = {p.relative_to(SNAPSHOTS["resume-docs"]).as_posix() for p in SNAPSHOTS["resume-docs"].rglob("*") if p.is_file()}
    assert not [p for p in docs if "/plans/" in p or p.startswith("harness/docs/plans") or "evals/corpora" in p]
    assert len([p for p in docs if p.endswith(".md")]) == 151 and len(docs) == 154
    served_notes = {p.relative_to(SNAPSHOTS["resume"]).as_posix() for p in SNAPSHOTS["resume"].rglob("*.md")}
    assert len(served_notes) == 20 and "profile/this-site.md" in served_notes
    sources = json.loads((EVALS / "corpora" / "resume-docs-54738bda4a58.SOURCE.json").read_text(encoding="utf-8"))["sources"]
    assert set(sources) == {"agent-protocol", "axis", "estate", "harness", "live-resume", "quantlay", "quantlay-infra"}
    assert sources["live-resume"]["commit"] == "e20d5612c521453a1feda14c9be59ee8b889d9bb" and sources["harness"]["commit"].startswith("4d57c9155aea")


def test_the_older_snapshots_and_version_one_are_untouched():
    v1 = manifest(V1)
    assert v1["version"] == "1" and v1["counts"]["total"] == 102
    assert {c["path"] for c in v1["source"]["corpora"]} == {"evals/corpora/resume-2026-12-08", "evals/corpora/resume-docs-2026-12-08"}
    text = (EVALS / "datasets" / V1 / "examples.jsonl").read_text(encoding="utf-8")
    assert hashlib.sha256(text.encode()).hexdigest() == v1["examples_sha256"]


# ---- the rule and its counts ----

def test_the_files_are_what_the_rule_writes_from_version_one_and_the_served_snapshot():
    for relative, text in V2.datasets().items():
        assert (EVALS / "datasets" / relative).read_text(encoding="utf-8") == text, f"{relative}: run evals/datasets/build.py"


def test_the_manifest_records_the_rule_the_counts_and_where_the_rows_came_from():
    m, v1 = manifest(NAME), manifest(V1)
    assert (m["name"], m["version"], m["agent"], m["retrieval"]) == (NAME, "2", "resume-ask", True)
    assert m["source"]["derived_from"] == {"dataset": "ask-trajectory", "version": "1", "examples_sha256": v1["examples_sha256"]}
    assert m["counts"]["by_split_kind"] == {"dev": DEV, "heldout": HELDOUT} and m["counts"]["total"] == 28 + 65 == len(rows(NAME))
    derivation = m["source"]["derivation"]
    assert "never edited or re-keyed" in derivation["rule"] or "never edited" in derivation["rule"]
    for split, per_kind in derivation["counts"].items():
        for kind, cell in per_kind.items():
            assert cell["v1"] == v1["counts"]["by_split_kind"][split][kind] and cell["kept"] + cell["dropped"] == cell["v1"]
            assert cell["kept"] == m["counts"]["by_split_kind"][split][kind] and cell["rekeyed"] <= cell["kept"]
    assert sum(c["rekeyed"] for k in derivation["counts"]["heldout"].values() for c in [k]) == 0         # a held-out row is never re-keyed
    assert derivation["rekeyed_dev_rows"] == ["ask-trajectory.wc-case-pages-to-one-page", "ask-trajectory.ms-weekly-publish-sealed"]
    assert [c["image"] for c in m["source"]["corpora"]] == [V2.IMAGE, V2.IMAGE]
    assert [c["path"] for c in m["source"]["corpora"]] == ["evals/corpora/resume-54738bda4a58", "evals/corpora/resume-docs-54738bda4a58"]
    assert [c["mount"] for c in m["source"]["corpora"]] == ["/library/resume/", "/library/resume-docs/"]
    assert m["source"]["budget"] == v1["source"]["budget"] and m["evaluators"] == v1["evaluators"] and m["judges"] == v1["judges"]


def test_a_kept_row_is_the_version_one_row_and_a_held_out_row_was_never_edited():
    v1 = {r["id"].split(".", 1)[1]: r for r in rows(V1)}
    changed = {"dev": [], "heldout": []}
    for r in rows(NAME):
        old = v1[r["id"].split(".", 1)[1]]
        assert r["id"] == f"{NAME}.{r['id'].split('.', 1)[1]}" and r["split"] == old["split"] and r["kind"] == old["kind"]
        assert r["source"]["derived_from"] == f"ask-trajectory@1:{r['id'].split('.', 1)[1]}" and r["source"]["corpus_snapshot"] == "54738bda4a58"
        if r["inputs"] != old["inputs"] or r["reference"] != old["reference"]:
            changed[r["split"]].append(r["id"])
    assert len(changed["heldout"]) == 0                                                          # (a count: the rows are not shown)
    assert changed["dev"] == [f"{NAME}.wc-case-pages-to-one-page", f"{NAME}.ms-weekly-publish-sealed"]
    assert {r["id"] for r in rows(NAME) if r["source"].get("rekeyed")} == set(changed["dev"])
    assert not [r for r in rows(NAME) if r["source"].get("rekeyed") and r["split"] == "heldout"]


def test_every_kept_row_is_true_of_the_served_snapshot_and_every_dropped_one_is_not():
    found = rows(NAME)
    failing = [r["id"] for r in found if V2.errors_of({**r, "id": f"ask-trajectory.{r['id'].split('.', 1)[1]}"}, FOUND, AT)]
    assert len(failing) == 0
    kept = {r["id"].split(".", 1)[1] for r in found}
    dropped = [r for r in rows(V1) if r["id"].split(".", 1)[1] not in kept]
    assert len(dropped) == 9 and sum(r["split"] == "heldout" for r in dropped) == 5 and sum(r["split"] == "dev" for r in dropped) == 4
    not_failing = [r["id"] for r in dropped if not V2.errors_of(V2.rekeyed(r), FOUND, AT)]
    assert len(not_failing) == 0                                                                  # each was dropped by the rule, none by hand
    assert kinds(dropped, "heldout") == {"single_fact": 0, "what_changed": 2, "multi_step": 0, "turnover_trap": 3}
    assert kinds(dropped, "dev") == {"single_fact": 0, "what_changed": 2, "multi_step": 2, "turnover_trap": 0}


def test_no_row_cites_a_private_plan_or_a_copy_of_the_eval_corpora():
    for r in rows(NAME):
        paths = [e["path"] for e in r["reference"]["evidence"]] + [f["source"]["path"] for f in r["reference"]["forbidden"] if f.get("source")]
        assert not [p for p in paths if "/plans/" in p or "evals/corpora" in p]
        assert all(FOUND[p]["public"] for p in paths if p in FOUND) and all(p in FOUND for p in paths)


def test_the_splits_stay_apart_and_the_ids_and_questions_are_unique():
    found = rows(NAME)
    assert len({r["id"] for r in found}) == len(found) and len({r["inputs"]["question"] for r in found}) == len(found)
    assert kinds(found, "dev") == DEV and kinds(found, "heldout") == HELDOUT
    assert not {r["inputs"]["question"] for r in found if r["split"] == "dev"} & {r["inputs"]["question"] for r in found if r["split"] == "heldout"}
    assert all(r["source"]["seen_in_tuning"] is (r["split"] == "dev") for r in found)


def test_a_row_is_dropped_by_the_rule_for_each_way_the_served_corpus_can_lack_its_evidence(tmp_path):
    """The rule on a synthetic row, so no held-out row is needed to see it work."""
    row = next(r for r in rows(V1) if r["split"] == "dev" and r["kind"] == "single_fact")
    assert V2.errors_of(row, FOUND, AT) == []
    evidence = row["reference"]["evidence"][0]
    for change, why in ((lambda r: r["reference"]["evidence"][0].update(path="/harness/docs/plans/0002-model-evals.md"), "not a document in the snapshot"),
                        (lambda r: r["reference"]["evidence"][0].update(quotes=["a line the served notes no longer have, word for word"]), "not in")):
        copy = json.loads(json.dumps(row))
        change(copy)
        errors = V2.errors_of(copy, FOUND, AT)
        assert errors and any(why in e for e in errors)
    assert evidence["path"] in FOUND


# ---- the spec that re-registers the study on it ----

def test_the_second_spec_is_about_this_dataset_this_image_and_these_counts():
    spec = yaml.safe_load((EVALS / "experiments" / "ask-trajectory-rankers-v2.yaml").read_text(encoding="utf-8"))
    m = manifest(NAME)
    assert spec["id"] == "ask-trajectory-rankers-v2" and spec["status"] in ("draft", "frozen") and spec["supersedes"] == "ask-trajectory-rankers"
    assert spec["dataset"]["name"] == NAME and spec["dataset"]["version"] == m["version"] == "2" and spec["agent"] == m["agent"]
    assert spec["dataset"]["counts"] == {"dev": DEV, "heldout": HELDOUT} == m["counts"]["by_split_kind"]
    corpus = spec["same_for_all_arms"]["corpus"]
    assert corpus["image"] == V2.IMAGE == spec["freeze"]["corpus_image"] == m["source"]["corpora"][0]["image"]
    assert corpus["notes"]["path"] == m["source"]["corpora"][0]["path"] and corpus["docs"]["path"] == m["source"]["corpora"][1]["path"]
    assert spec["same_for_all_arms"]["answer_model"]["arm_agents"].startswith("eval-only siblings") and "section 10)" not in spec["same_for_all_arms"]["answer_model"]
    if spec["status"] == "draft":
        assert spec["freeze"]["estimated_cost_usd"] is None and spec["freeze"]["dataset_sha256"] is None and spec["freeze"]["harness_sha"] is None
    else:       # the freeze commit fills them, from this dataset's manifest
        assert spec["freeze"]["dataset_sha256"] == m["examples_sha256"] and re.fullmatch(r"[0-9a-f]{40}", spec["freeze"]["harness_sha"])
    assert set(spec["hypotheses"]) == {"H1", "H2", "H3", "H4"} and set(spec["arms"]) == {"cosine", "rerank", "euler_frenet"}
    assert spec["same_for_all_arms"]["context_budget"] == m["source"]["budget"] and spec["runs"]["per_arm"] == 3
