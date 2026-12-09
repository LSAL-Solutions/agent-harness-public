# Agent task ledger

One line per task, newest state first. Kept current by the agent working the handoffs; the
user reads this to see where each thread stands. Statuses: TODO · DOING · DONE · BLOCKED ·
WAITING (needs the user's decision).

## Team-card agent (handoff V3, 19 Sep)

| # | Task | Status | Note |
|---|------|--------|------|
| C1 | Map handoff onto repo; read carousel agent's changes | DONE | Recipes already in `matchup_geometry.dart` (arch/asymmetric/chamfer); rail item lays codes via `insetAt`; frame path still on old radii |
| C2 | Record game→family assignments before geometry change | DONE | `docs/evidence/team-card/family-assignment-before-recipe-v3.tsv` (16 games, unchanged by this work) |
| C3 | Agree shared interface with carousel agent | DONE | Carousel agent agreed the boundary; `_MarkFit` now reads insets via `safeRegion`; they own the final golden regen |
| C4 | "Before" evidence at 268/320/380 × families × 1x/2x | DONE | `docs/evidence/team-card/matrix-{frame,rail}-{1,2}x-before.png` — frame path: squeezed/ellipsized identity at 268@2x, duplicate code fallback, different geometry from rail |
| C5 | One contour for frame surfaces (`MatchupContourBorder` = rail endpoint) | DONE | Grid, phone list, hero, review draw the family contour (`MatchupContourBorder`); compact rendition = same recipe at strength .45 |
| C6 | Shape-safe identity/mark layout from the path, whole-or-nothing | DONE | `MatchupFieldFit`: details block → role label → never the code; whole-or-nothing marks; verified in after-matrix at 268 / 2x |
| C7 | Caption laid from the path (lower corners) | DONE | `ShapeSafeCaption` in `game_card.dart` |
| C8 | Fit reporting to parent | DONE | `MatchupFieldFit.fits` + `minReadableWidth(context, family:, mediaHeight:, away:, home:)` published; carousel agent notified |
| C9 | Rewrite `matchup_shape_test` to V3 (perimeter, no shape tween, path-bounds for all 3 families) | DONE | V3 shape tests pass (one-definition within .5 px, selection moves nothing, path-bounds for 3 families × 268/320/380 × 1x/2x, keyboard activation) |
| C10 | "After" matrix + hero/row/review specimens, both themes | DONE | `matrix-frame-{1,2}x-after.png` incl. phone rows + featured banner at 900/390; no overflow, identity whole, marks whole-or-nothing |
| C11 | Docs: `expressive-matchup-cards.md` V3 | DONE | `docs/expressive-matchup-cards.md` Version 3 |

## Palette/material agent (closeout V1, 19 Sep)

| # | Task | Status | Note |
|---|------|--------|------|
| P1 | Re-measure textured ink contrast with the ACTUAL painters (pixel scan), all 32 × 3 variants × 2 finishes | DONE | `docs/evidence/team-card/texture-scan.tsv`: 96/96 table surfaces ≥ 4.5 under the real painter (tightest PIT 4.87); #674D93 = 4.44 at the product ink α .9 (flat 4.94); forest GB 7.76 / 5.13 / 5.88 |
| P2 | Minnesota: keep #674D93 if it passes P1; #5F3896 stays a measured fallback | DONE | #674D93 KEPT as preferred base: painter-measured 4.71 (trowel) / 4.76 (matte); #5F3896 recorded fallback (5.42 / 5.76). Chip variation now steps away from the ink |
| P3 | Green Bay: forest family #1B3824 / #2F573C / #9DC2A7 as a scoped digital exception with its own decorative anchor (~153°) | DONE | Forest family installed as a scoped digital exception (decorative anchor #2F573C, hue 152.5–153.3°; identity anchor #203731 on record); painter 5.46/5.62 base · 6.11/6.38 lighter · 8.31/8.65 deeper; #0B372E recorded fallback |
| P4 | Quiet material check: 2–3 broad marks, ±.006–.012 OKLab, grain ±.001, normalized field, both painters same character | VOID | texture is not to change (user ruling 19 Sep) |
| P5 | Muting audition: C×0.90 OKLCh once, gates re-run (Lab C* floor, hue, site ΔE, 992 pairings, textured contrast) | VOID | texture is not to change (user ruling 19 Sep) |
| P6 | Boards: current · faint+current · faint+muted; both themes, both painters; GB, MIN, DEN/KC, near pairs, small X/O | VOID | texture is not to change (user ruling 19 Sep) |
| P7 | Report build status separately; explorer compile errors are the carousel agent's | DONE | Tree analyzes with 0 errors; my gates + shape tests pass; 4 tactile goldens + shared goldens await the carousel agent’s final regen; `games_test` [4,1]/[302,88] is theirs |

## Reversal, 19 Sep (user ruling)

The ask was: no repeated team colours, no blending into the page — **not** a different texture. The plaster is back to exactly what shipped (`paintQuantlayTactile`, bone/carbon pooling, 38 passes); the matte painter, the finish switch and its menu entries are removed. `test/team_plaster_test.dart` now models the shipped plaster (the original conservative stack) for the ink law. P4/P5/P6 are void: no material change, no muting — the colour table stands as installed (GB forest exception, MIN #674D93). Open: none of the texture questions. Under the shipped plaster one surface failed the ink law — Carolina base #90B1CF at 4.33 — lifted one step on its own hue to #99BBD9 (4.71). The carousel agent's `TactileRasterCache` is wired back into `TactileFinish` after my restore had dropped it. Under the shipped plaster 16 more surfaces sat under 4.5 (they had been gated against the quieter grain); each moved the smallest OKLab lightness step away from its ink on its own hue — see `docs/portola-palette.json` `shippedPlasterSteps`. Minnesota base is now #553B7F (the preferred #674D93 is 3.70 under the shipped pooling); Green Bay base #285036. League min CIEDE2000 between bases 4.48; no repeats, none within 10 of the site chrome.

## Waiting on the user

| Decision | Options | Where to look |
|---|---|---|
| Green Bay | sign off the forest family as rendered, or fall back to #0B372E | `palette-audition-*.png` GB@MIN / MIN@GB / GB@NYJ |

## Not started / not mine

| Task | Status | Note |
|------|--------|------|
| X/O expressive carousel handoff V2 | — | Carousel agent's; the doc never reached this session as a file |
| Research-builds / "decisions" multi-ticket sheet | — | Needs its own handoff |
