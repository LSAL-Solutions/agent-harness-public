# Market and model comparison

18 September 2026 · Implementation of the "Quantlay: market and model comparison" handoff, Version 1, fitted to the current theme and framework. It replaces the "Odds vs Quantlay" panel in the game workspace.

## Field-to-source map

| Field | Source in the repository | State |
| --- | --- | --- |
| Selected event | `ExplorerQuestion` on the explorer controller; `ExplorerMarketDefinition.forQuestion` gives outcome, threshold, line, period, overtime and settlement | available |
| Model chance | `bundle.countFor(question) / bundle.populationCount`: the retained population's own count for this exact question, unrounded until shown | available |
| Equivalent odds | `equivalentAmericanOdds(chance)` from the unrounded chance; null at 0% and 100%, shown as a dash with the reason in Sources & rules | available |
| Quote | `controller.comparisonPrice`: a real `ExplorerPrice` accepted through `acceptQuote` only when its game, question, definition and forecast digest match exactly; otherwise the reader's example price | adapter absent — the live feed's `prices` are empty by design, so no real quote is ever accepted today |
| Implied chance | `ExplorerPrice.impliedChance`, raw American conversion, labelled as before the bookmaker's margin | available |
| Freshness | The live scope's `freshFor` and clock; a quote older than that is dated in the evidence and not compared | available when a feed scope is present |
| Forecast time | `bundle.dateLabel` and `timeLabel` from the member's `issueAt`, kept separate from any quote time | available |
| Market catalog | Three families with one line each: home win or away win, home −6.5, total over 47.5 | available; no alternate lines exist to pick from |
| Market detail | `onReadout` opens the shared market brief's Readout on the same selection | available |

## What changed

- **Heading** is *Market & model*, true whether or not a quote exists. The matchup and family sit at the right in small capitals.
- **Controls.** Win / Spread / Total stays as the named selection. The two chevrons that cycled families silently are gone. The Win family keeps its two side chips. Spread and Total show their one offered line as text, since the catalog has no alternatives to pick from.
- **Hierarchy.** The outcome heading reads as the quick outcomes do — *Kansas City by 7+* — with the line and scope beneath it: *KC −6.5 · Full game · Includes OT*. *Quantlay chance* leads at display size; *Equivalent odds* follows at headline size, at the right on a wide panel and stacked beneath on a narrow one. Each number sits under its own name, which corrects the inverted association of the earlier panel.
- **The graphic** is one 0–100% scale: a filled circle in the simulation colour for Quantlay, named directly, and an outlined neutral diamond for a matching quote's unadjusted implied chance. Names that would collide take separate lanes; points never move. Nothing is drawn for a quote that does not exist, and a stale quote draws nothing either.
- **The sentence** under the scale is factual: *No matching sportsbook quote.*, or the quote's price, its unadjusted implied chance and the difference in percentage points from unrounded values, or, for a quote that is not current, its date and no comparison. No verdict.
- **Explore this outcome** opens the existing market brief on the same selection.
- **Provenance.** The saved forecast time stays visible. *Sources & rules* expands to the exact outcome and settlement, the count behind the chance and its basis, what equivalent odds are, the quote or example's identity, and the forecast identity. *Try an example price* lives inside it: the example is named as the reader's own, draws the second mark, and can be removed. It never becomes a quote.
- **Height.** When the chart row gives the panel more height than its content needs, the provenance takes the foot instead of leaving a blank region.

## Not done

- No real quote adapter exists; binding one is the feed's `prices` becoming non-empty and reaching `acceptQuote`. The panel needs no change.
- Richer Charts-tab views wait for confirmed capabilities.
- A settled game routes nowhere special from this panel; results belong to What happened.

## Verification

`test/market_model_panel_test.dart` covers the label association and reading order, the removed arrows, the family and side switching with their scope lines, the example price's mark and sentence and its removal, a matching quote's comparison and the stale quote's dated status without a gap, the Explore route, the narrow stack and the bounded-height foot.
