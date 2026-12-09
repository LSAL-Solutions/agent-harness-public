"""`QuantlayResearchReportV2`: the report's shape and each field's limits, ported from the datastore's contract
(quantlay `backend/db/0012_reports.sql`, `0023`). The report below is the one the datastore's own test accepts."""

import pytest
from pydantic import ValidationError

from agent_harness.tools.quantlay_report import AREAS, QuantlayResearchReportV2

GAME = "2026_06_DAL_PHI"


def valid_report(**changes):
    return {
        "object": "QuantlayResearchReportV2", "gameId": GAME, "checkpoint": "pregame",
        "cutoff": "2026-10-11T16:00:00.000Z", "inputSha256": "a" * 64, "sourceRevision": 0, "status": "ready",
        "headline": "The edge is up front", "dek": "Why the central matchup matters", "leadClaimIds": ["claim-1"],
        "sections": [{"heading": f"Section {i}", "paragraphs": [{"text": "Original prose.", "claimIds": ["claim-1"]}]}
                     for i in range(3)],
        "claims": [{"id": "claim-1", "kind": "interpretation", "text": "The supported claim.",
                    "sourceIds": ["source-1"]}],
        "sources": [{"id": "source-1", "kind": "published", "title": "The forecast",
                     "availableAt": "2026-10-11T12:00:00Z", "url": "https://lab.quantlay.world/backend/rest/v1/x"}],
        "coverage": {area: {"status": "covered", "note": "In the article."} for area in AREAS},
        "presentation": {
            "layout": "matchup", "focus": {"title": "The decisive question", "text": "A takeaway",
                                           "claimIds": ["claim-1"]},
            "insights": [{"title": "One unit", "text": "Mechanism", "claimIds": ["claim-1"]},
                         {"title": "The answer", "text": "Countercase", "claimIds": ["claim-1"]}],
            "charts": [], "chartsUnavailableReason": "No defensible chart.", "media": [],
            "mediaSearch": {"videos": {"status": "unavailable", "note": "None before the cutoff."},
                            "images": {"status": "unavailable", "note": "No eligible image."}}},
        "limitations": [], **changes}


def refused(**changes):
    """The fields a change to the valid report is refused at."""
    with pytest.raises(ValidationError) as error:
        QuantlayResearchReportV2.model_validate(valid_report(**changes))
    return {".".join(str(part) for part in found["loc"]) for found in error.value.errors()}


def chart(**changes):
    return {"id": "chart-1", "kind": "comparison", "afterSection": 0, "title": "A question", "takeaway": "A takeaway",
            "claimIds": ["claim-1"], "measure": "model", "metric": "Simulation win share", "unit": "percent",
            "max": 100, "scope": "The run, its support and period",
            "points": [{"label": "A", "value": 58, "claimIds": ["claim-1"]},
                       {"label": "B", "value": 41, "claimIds": ["claim-1"]}], **changes}


def presented(**changes):
    base = valid_report()["presentation"]
    return {"presentation": {**base, **changes}}


def test_the_report_the_datastore_accepts_is_a_report():
    report = QuantlayResearchReportV2.model_validate(valid_report())
    assert report.headline == "The edge is up front" and len(report.sections) == 3
    # what the datastore is sent is the report as written, without the fields it left out
    sent = report.model_dump(mode="json", exclude_none=True)
    assert sent == valid_report() and "publisher" not in sent["sources"][0]


def test_the_schema_names_every_part_of_the_report():
    schema = QuantlayResearchReportV2.model_json_schema()
    named = set(schema["$defs"])
    assert {"Presentation", "Chart", "Media", "Source", "Coverage"} <= named
    assert set(schema["$defs"]["Coverage"]["properties"]) == set(AREAS)
    assert schema["properties"]["sections"]["minItems"] == 3


def test_each_mistake_is_named_at_its_field():
    assert refused(object="QuantlayResearchReportV1") == {"object"}
    assert refused(status="done") == {"status"}
    assert refused(headline="x" * 181) == {"headline"}
    assert refused(sections=valid_report()["sections"][:2]) == {"sections"}
    assert refused(limitations=["x" * 1601]) == {"limitations.0"}
    assert refused(inputSha256="abc") == {"inputSha256"}
    assert refused(cutoff="2026-10-11T16:00:00") == {"cutoff"}
    missing = valid_report()
    del missing["coverage"]["market"]
    with pytest.raises(ValidationError) as error:
        QuantlayResearchReportV2.model_validate(missing)
    assert [found["loc"] for found in error.value.errors()] == [("coverage", "market")]


def test_a_source_is_a_public_link_with_a_clock_and_a_web_source_names_its_publisher():
    web = {"id": "source-2", "kind": "web", "title": "A page", "url": "https://example.org/x",
           "availableAt": "2026-10-10T12:00:00Z"}
    sources = [valid_report()["sources"][0], web]
    assert refused(sources=sources) == {"sources.1"}
    assert QuantlayResearchReportV2.model_validate(valid_report(sources=[
        valid_report()["sources"][0], {**web, "publisher": "The League", "retrievedAt": "2026-10-10T13:00:00Z"}]))
    private = {**valid_report()["sources"][0], "url": "https://user:pw@example.org/x"}
    assert refused(sources=[private]) == {"sources.0.url"}
    assert refused(sources=[{**valid_report()["sources"][0], "url": "http://example.org/x"}]) == {"sources.0.url"}


def test_missing_evidence_needs_a_visible_limitation():
    gone = valid_report()
    gone["coverage"]["props"] = {"status": "unavailable", "note": "No lines posted."}
    with pytest.raises(ValidationError, match="status limited, with a limitation"):
        QuantlayResearchReportV2.model_validate(gone)
    gone.update(status="limited", limitations=["No prop lines were posted before the cutoff."])
    assert QuantlayResearchReportV2.model_validate(gone)


def test_a_chart_is_drawn_to_scale_and_charts_and_their_reason_exclude_each_other():
    ok = presented(charts=[chart()], chartsUnavailableReason=None)
    assert QuantlayResearchReportV2.model_validate(valid_report(**ok))
    assert refused(**presented(charts=[chart()])) == {"presentation"}                  # charts and a reason
    assert refused(**presented(charts=[], chartsUnavailableReason=None)) == {"presentation"}   # neither
    assert refused(**presented(charts=[chart(max=1)], chartsUnavailableReason=None)) == {"presentation.charts.0"}
    assert refused(**presented(charts=[chart(unit="percent", max=1.0)], chartsUnavailableReason=None)) == {
        "presentation.charts.0"}
    assert refused(**presented(charts=[chart(points=chart()["points"][:1])], chartsUnavailableReason=None)) == {
        "presentation.charts.0.points"}
    twin = chart()["points"] + [{"label": "A", "value": 1, "claimIds": ["claim-1"]}]
    assert refused(**presented(charts=[chart(points=twin)], chartsUnavailableReason=None)) == {
        "presentation.charts.0"}
    assert refused(**presented(charts=[chart(unit="furlongs")], chartsUnavailableReason=None)) == {
        "presentation.charts.0.unit"}
    assert refused(**presented(charts=[chart(), chart(id="c2"), chart(id="c3")],
                               chartsUnavailableReason=None)) == {"presentation.charts"}
    stray = chart(color="red")                                                          # style is Quantlay's
    assert refused(**presented(charts=[stray], chartsUnavailableReason=None)) == {"presentation.charts.0.color"}


def test_a_media_card_is_a_video_link_or_a_credited_image_and_the_search_says_what_was_found():
    video = {"id": "video-1", "type": "video", "afterSection": 1, "title": "A press conference",
             "sourceId": "source-1", "relevance": "Why it helps"}
    image = {**video, "id": "image-1", "type": "image", "imageUrl": "https://example.org/a.jpg", "alt": "A play",
             "caption": "A caption", "credit": "A photographer",
             "rights": {"basis": "licensed", "url": "https://example.org/license"}}
    found = {"videos": {"status": "found", "note": "One press conference."},
             "images": {"status": "found", "note": "One photo."}}
    assert QuantlayResearchReportV2.model_validate(valid_report(**presented(media=[video, image],
                                                                              mediaSearch=found)))
    assert refused(**presented(media=[{**video, "alt": "a"}], mediaSearch=found)) == {"presentation.media.0"}
    assert refused(**presented(media=[{**image, "rights": None}], mediaSearch=found)) == {
        "presentation.media.0"}
    # the search outcome must match the cards
    assert refused(**presented(media=[video])) == {"presentation"}
    assert refused(**presented(media=[video], mediaSearch=found)) == {"presentation"}
    assert refused(**presented(media=[], mediaSearch=found)) == {"presentation"}
