"""`QuantlayResearchReportV2`: the game report as the agent writes it, and the shape the datastore takes.

The authority is the database: `reports.report_problems` (quantlay `backend/db/0012_reports.sql`, `0023`), which also
checks what a document alone can't: that its identity is the request's, that every source was available by the
cutoff, that each claim, paragraph and chart point is bound to an admitted source, and that a media card names a
web source. This model is the shape of the document and each field's limits, ported from the same checks, so that

- a report the agent wrote to a file is checked before it is sent (`tools.publish`), and
- a mistake in the shape comes back as a named field ("presentation.charts.0.points: at least 2 items"), not as one
  failure of the whole text.

A limit here is the database's: keep them together (the schema test in `tests/test_quantlay_report.py` carries the
report the database's own test accepts).
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

AREAS = ("overview", "teams", "players", "flow", "props", "market", "matchups", "coaching", "history", "availability")
TIMED = re.compile(r"(Z|[+-]\d\d:\d\d)$")
HTTPS = re.compile(r"^https://[^/?#@\s]+([/?#]\S*)?$")


def text(longest, *, shortest=1):
    """Non-blank text of at most `longest` characters (the database's `text_ok`)."""
    return Annotated[str, StringConstraints(min_length=shortest, max_length=longest, pattern=r"\S")]


def _https(value: str) -> str:
    if not HTTPS.fullmatch(value):
        raise ValueError("a public https link: no credentials before the host, no spaces")
    return value


def _timed(value: str) -> str:
    if not TIMED.search(value):
        raise ValueError("a time with its zone, such as 2026-10-11T16:00:00Z")
    return value


Link = Annotated[str, StringConstraints(max_length=100000), AfterValidator(_https)]
Time = Annotated[str, AfterValidator(_timed)]
Ids = Annotated[list[text(100)], Field(min_length=1)]


class Shape(BaseModel):
    """A part the database lists the keys of (`only_keys`): any other key is refused."""

    model_config = ConfigDict(extra="forbid")


class Part(BaseModel):
    """A part the database doesn't list the keys of: what it doesn't know is left out."""

    model_config = ConfigDict(extra="ignore")


class Paragraph(Part):
    text: text(12000)
    claimIds: Ids


class Section(Part):
    heading: text(180)
    paragraphs: Annotated[list[Paragraph], Field(min_length=1)]


class Claim(Part):
    id: text(100)
    kind: Literal["fact", "estimate", "interpretation", "hypothesis"]
    text: text(2000)
    sourceIds: Ids


class Source(Part):
    id: text(100)
    kind: Literal["published", "observed", "model", "market", "web"]
    title: text(500)
    url: Link
    availableAt: Time
    publisher: text(150) | None = None
    retrievedAt: Time | None = None

    @model_validator(mode="after")
    def web_provenance(self):
        if self.kind == "web" and (self.publisher is None or self.retrievedAt is None):
            raise ValueError("a web source needs its publisher and retrievedAt")
        return self


class Area(Part):
    status: Literal["covered", "unavailable", "not_applicable"]
    note: text(1600)


class Coverage(Part):
    """Every area, each said covered, unavailable or not applicable, with a note."""

    overview: Area
    teams: Area
    players: Area
    flow: Area
    props: Area
    market: Area
    matchups: Area
    coaching: Area
    history: Area
    availability: Area


class Takeaway(Shape):
    title: text(100)
    text: text(600)
    claimIds: Ids


class Point(Shape):
    label: text(100)
    value: float = Field(ge=0)
    claimIds: Ids


class Chart(Shape):
    id: text(100)
    kind: Literal["comparison", "sequence"]
    afterSection: int = Field(ge=-1)
    title: text(180)
    takeaway: text(600)
    claimIds: Ids
    measure: Literal["observed", "model", "market"]
    metric: text(100)
    unit: Literal["percent", "count", "yards", "points", "seconds"]
    scope: text(600)
    max: float = Field(gt=0)
    points: Annotated[list[Point], Field(min_length=2, max_length=8)]

    @model_validator(mode="after")
    def drawn_to_scale(self):
        if self.unit == "percent" and self.max != 100:
            raise ValueError("a percent chart's max is 100, with values in percentage points (58, not .58)")
        if any(point.value > self.max for point in self.points):
            raise ValueError("every point's value is within 0 and max")
        if len({point.label for point in self.points}) != len(self.points):
            raise ValueError("each point has its own label")
        return self


class Rights(Shape):
    basis: Literal["owned", "licensed", "public_domain", "permission"]
    url: Link


class Media(Shape):
    id: text(100)
    type: Literal["video", "image"]
    afterSection: int = Field(ge=-1)
    title: text(180)
    sourceId: text(100)
    relevance: text(600)
    imageUrl: Link | None = None
    alt: text(300) | None = None
    caption: text(600) | None = None
    credit: text(200) | None = None
    rights: Rights | None = None

    @model_validator(mode="after")
    def its_kind(self):
        photo = (self.imageUrl, self.alt, self.caption, self.credit, self.rights)
        if self.type == "image" and any(value is None for value in photo):
            raise ValueError("an image has imageUrl, alt, caption, credit and rights")
        if self.type == "video" and any(value is not None for value in photo):
            raise ValueError("a video is a source link: none of imageUrl, alt, caption, credit or rights")
        return self


class Search(Shape):
    status: Literal["found", "unavailable"]
    note: text(600)


class MediaSearch(Shape):
    videos: Search
    images: Search


class Presentation(Shape):
    layout: Literal["matchup", "game_flow", "turning_point"]
    focus: Takeaway
    insights: Annotated[list[Takeaway], Field(min_length=2, max_length=4)]
    charts: Annotated[list[Chart], Field(max_length=2)]
    chartsUnavailableReason: text(600) | None = None
    media: Annotated[list[Media], Field(max_length=5)]
    mediaSearch: MediaSearch

    @model_validator(mode="after")
    def whole_story(self):
        if not self.charts and self.chartsUnavailableReason is None:
            raise ValueError("no charts: say why in chartsUnavailableReason")
        if self.charts and self.chartsUnavailableReason is not None:
            raise ValueError("charts and chartsUnavailableReason are not both present")
        ids = [item.id for item in (*self.charts, *self.media)]
        if len(set(ids)) != len(ids):
            raise ValueError("each chart and media card has its own id")
        for kind, search in (("video", self.mediaSearch.videos), ("image", self.mediaSearch.images)):
            found = sum(1 for card in self.media if card.type == kind)
            if (search.status == "found") != (found > 0) or found > (3 if kind == "video" else 2):
                raise ValueError(f"mediaSearch.{kind}s says {search.status}, with {found} cards (at most "
                                 f"{3 if kind == 'video' else 2})")
        return self


class QuantlayResearchReportV2(Part):
    """A game's standalone report, as the datastore takes it. The datastore adds `generatedAt`, `writer`, `reportId`
    and the run's provenance."""

    object: Literal["QuantlayResearchReportV2"]
    gameId: text(100)
    checkpoint: text(100)
    cutoff: Time
    inputSha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    sourceRevision: int = Field(ge=0)
    status: Literal["ready", "limited"]
    headline: text(180)
    dek: text(800)
    leadClaimIds: Ids
    sections: Annotated[list[Section], Field(min_length=3, max_length=24)]
    claims: Annotated[list[Claim], Field(min_length=1, max_length=300)]
    sources: Annotated[list[Source], Field(min_length=1, max_length=150)]
    coverage: Coverage
    presentation: Presentation
    limitations: list[text(1600)]

    @model_validator(mode="after")
    def says_what_is_missing(self):
        if any(getattr(self.coverage, area).status == "unavailable" for area in AREAS) and (
                self.status != "limited" or not self.limitations):
            raise ValueError("missing evidence needs a visible limitation: status limited, with a limitation")
        return self
