# Research reports as editorial pages

New research writes `QuantlayResearchReportV2`. The public reader still accepts immutable V1 articles. The ready event stays V1; this is the article body, not its request identity or cutoff. The report datastore takes only V2 for new reports and checks this presentation contract before it publishes one (quantlay-infra `apps/quantlay-reports`, [DELIVERY.md](DELIVERY.md)).

The LLM selects a game-specific editorial structure. The site renders it with existing tokens; no model-generated CSS, HTML, color codes, fonts, dimensions, chart images or embed code is accepted.

| Choice | When it helps | Rendering |
| --- | --- | --- |
| `matchup` | Protection versus rush, coverage versus target roles, competing unit advantages | Focus card and responsive paired matchup cards |
| `game_flow` | Opening scripts, halftime adjustments, possession constraints | Focus and numbered game phases |
| `turning_point` | A decisive change in the game thesis | Prominent focus, opening explanation, then consequences |

Every choice uses `ReadingSection`, `ReadingCard`, `QSurfaceColumns`, `QColumn`/`QWrap`, `context.qlType`, `context.qlSpacing`, inherited Material controls and `QuantlayBarTokens`. Changes to the site's type, density, surfaces or appearance propagate to all reports. Cards stack at narrow widths and larger reader text sizes; exact chart values do not require hover or color. Aspect ratios describe chart/photo geometry, not a new spacing scale.

## The visual contract

`presentation` contains `layout`, one `focus` and two to four `insights` (`title`, `text`, `claimIds`), `charts`, `media`, and `mediaSearch`. The server rejects unknown presentation fields. All claims resolve through the article's source ledger; source links appear beside prose, takeaways and charts as well as in the complete source drawer.

- Use one or two charts. Each has `id`, `kind` (`comparison` or chronological `sequence`), `afterSection`, `title`, `takeaway`, `claimIds`, `measure` (`observed`, `model`, `market`), `metric`, `unit`, `scope`, `max`, and two to eight `points` (`label`, `value`, `claimIds`). Values are finite and nonnegative; axes start at zero. Percent uses 0–100, not fractions. Units are percent/count/yards/points/seconds. Scope explains sample, period, condition, support and qualification. Do not mix forecast/observation/market series or different contracts without an explicit comparable definition. No fabricated uncertainty or decorative numbers.
- If no useful chart is defensible, use an empty array and a visible `chartsUnavailableReason`. Never provide that field alongside actual charts.
- `afterSection` is a zero-based section index; `-1` inserts after the opening area. Place visuals near their explanation, breaking up the article rather than collecting them at the bottom.
- Video cards (up to three) contain `id`, `type: video`, `afterSection`, `title`, `sourceId`, `relevance`. Their admitted web source provides the canonical HTTPS watch-page link, publisher and cutoff-safe date. Videos open at the publisher; no autoplay, iframe, guessed thumbnail or unverified transcript quotation.
- Photos (up to two) use the same common fields with `type: image`, plus verified `imageUrl`, `alt`, `caption`, `credit`, and `rights: {basis, url}`. Allowed rights bases: owned, licensed, public_domain, permission. The source page, credit and rights evidence are clickable. Use any license-required attribution or modification statement in the credit/caption. A failed or browser-blocked image retains its caption and source link. The layout reserves space while loading. The renderer uses the normal Flutter image loader; [Flutter's image documentation](https://api.flutter.dev/flutter/widgets/Image/Image.network.html) explains cross-origin restrictions. It does not proxy arbitrary URLs or bypass the source host's settings.
- `mediaSearch.videos` and `.images` each record `status: found|unavailable` and a concrete `note`. Found requires at least one admitted card. Media is optional when relevance, chronology, access or image rights cannot be established. Do not fill the page with unrelated media or future highlights. A source page being public is not itself permission to display its photos.

The context researcher discovers and reads original video/photo pages; the tensor researcher returns exact small chart tables; the independent reviewer checks relevance, dates, image credit/rights and chart arithmetic against original evidence. The model selects content order, but cannot change the site's visual language or rewrite the source cutoff.

## Examples and verification

[`rich_report_example.json`](rich_report_example.json) is a validated **synthetic presentation fixture**, using the same fictional 58% baseline and 37% conditional PHI shares as the existing examples. It is deliberately not a completed researched preview. It contains no fabricated real video or photo attribution. The full narrative example remains [MATCHUP_EXAMPLE.md](MATCHUP_EXAMPLE.md). Tests add clearly labeled synthetic media records to exercise clickable video/source/credit links and image-failure behavior.

Node tests cover chart bounds, identity, claim binding, layout/style refusal, cutoff-safe media, image rights and delivery through the real local JetStream worker/HTTP service. Flutter tests cover V1 compatibility, V2 rendering, all three layouts with site-token overrides in light/dark appearances at narrow width and enlarged text, exact chart labels and clickable media attribution. These tests validate delivery/rendering contracts; deployed research quality still requires real-model review.
