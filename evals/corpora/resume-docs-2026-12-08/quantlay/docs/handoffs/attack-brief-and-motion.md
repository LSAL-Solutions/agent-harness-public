# Attack study, material hierarchy and navigation

> Update, 18 September 2026: game-page attack, market and path details now share the screen-edge brief described in [Market filters, shared brief, and checkpoints](market-filters-and-checkpoints.md). Standalone attack routes remain available; the game-page flow no longer opens a second brief surface.


The game workspace presents one attack study: switch the attacking team, then read Run and Pass together. At 580 px of available study width the charts sit alongside each other; narrower studies stack them. A selected lane or depth updates its exact comparison. “Explore the run/pass” opens that selection in the full brief, while the main attack action opens Overview.

The Players pane now contains separate away and home carousels divided by a quiet Material divider. Each keeps its own scroll position. Card widths and player detail behavior are unchanged; captions can grow with text scaling. The original team tabs are unnecessary with both teams visible.

## Evidence and interpretation

`npm run export:homepage` also runs `scripts/export_attack.py`. This reads the existing `BACKFILL_V2_G1/season_2025/events.parquet` from quantmodel-data, without modifying or fitting it. `QUANTLAY_EVENTS` can select another verified copy of that file. Python with pyarrow and numpy is needed only to regenerate the export; runtime, tests and builds use committed JSON.

The cohort is the 2025 full season, **including regular season and postseason**, matching the existing conditioned export. Passing depth is derived from exact `air_yards` on rows with bf03 `type_code` 0, 1 or 3 and an identified receiver. Sacks, scrambles and throws without an assigned receiver are separate exclusions. Behind-the-line, short, intermediate, deep and unknown counts sum to the target denominator. These are not route-charted target counts or all dropbacks. The export records source SHA-256, filter, revision and its own digest, then binds each offense/opponent pairing to the saved game and forecast digest in the homepage context.

For example, Denver has 642 targeted throws: 135 behind the line, 320 short, 108 intermediate and 79 deep, with 0 missing depths. Its 678 attempts also contain 36 unassigned throws. Those numbers are read from admitted events, not reconstructed from rounded percentages. Kansas City’s defense is a separate observed cohort.

Run continues to use the conditioned source: seven fixed lanes, with unspecified and unpublished counts retained outside the fan. A source cell below six observations remains unpublished, never zero. Equal-angle paired sectors use an area-proportional annular radius and common 10/25/50% guides (100% if required). The two series are offense carry share and opponent **rushes-faced share**, not success rates. Median yards and published p10/p25/p50/p75/p90 intervals use their own common yards axis. No continuous density is fabricated from quantiles.

Pass ribbons preserve the same count-proportional thickness at both ends. Pointer hit testing uses the painted ribbon paths; labeled buttons provide keyboard and screen-reader alternatives. Labels expand for OS text scaling. The exact-data section exposes counts, shares, gains, exclusions and definitions independently of either canvas.

Historical usage is not a forecast probability, and comparing two historical cohorts does not establish a causal matchup adjustment. Situational, availability, pressure, personnel and route/coverage causal claims remain unavailable until an admitted comparison exists.

## The brief and chat

`AttackEvidence` captures game, forecast revision, offense, defense, chapter, selection, observation source and stable result ID. The brief is one scrolling article with persistent Back/chapter controls, narrow prose and wider charts. Brief, Skeptical, Studio and Film room are factual templates; they vary framing while sharing the same evidence object and numerical findings.

“Ask about this” returns to the existing game chat with that context. It preserves an unfinished draft, otherwise prefills “Explain this attack.” The same resolver materializes the selected evidence and sources. A game change clears the active attack context; pinned answers retain their original identities. Returning from the brief restores the existing game widget, outcome, selected path and scroll position.

## Texture, typography and shape hierarchy

- Selected chips and segmented controls use a broad, low-opacity plaster wash without trowel outlines. Their existing semantic fill remains visible.
- Team imagery and geometric navigation retain the stronger local clay finish. Reading and chart surfaces stay smooth.
- Each team is laid in one Portola pigment, and carries that plaster on either side of a card. The earlier rule here — deeper tones at home, the companion swatches Society, Havana, Aberdeen, Sirene and Gem away — is superseded: those five swatches are the site's own chrome (Society is ΔE2000 0.0 from the tools-bar clay), and pinning every away half to one of them put 32 teams on 5 pale tones. Pigments, the approved lighter/deeper alternates and the per-surface ink are centralized in `QuantlayTeamPlasters` and `QuantlayMatchupStyle.pair`; the gates are held by `test/team_plaster_test.dart`. Small player-card tonal variants stay within the same team family. These are interface identities, not claims about that game’s uniform.
- The latest whole-card handoff supersedes separate team masks: `QuantlayMatchupShapes` assigns each canonical game a stable broad outer silhouette. Joined team media and smooth captions share that boundary. Hover opens the quieter corners; selection strengthens the primary curve. Portrait texture stays in a small photo window. See [Expressive matchup cards](expressive-matchup-cards.md).
- Roboto Flex editorial treatments are limited to orientation headlines and the exact Quantlay probability on the homepage/game. The same settled width/weight is used for every probability, so type weight does not imply confidence. A 220 ms one-shot change emphasizes a new result without interpolating the digits.

Palette provenance remains in `roman-clay-palette.json`; values are digital references, not physical paint specifications. Reference: https://portolapaints.com/collections/roman-clay

## Reusable Material motion

`QuantlayMotion` and `quantlayRoute` centralize Flutter’s official `animations` patterns. Fade-through handles peer destinations; shared-axis Z handles navigation into an evidence brief. The existing short fade for transient menus and sheets remains distinct from page navigation. All platforms inherit the page transition theme. Forward/back take 280 ms; reduced motion uses immediate route changes. The existing first-visit masthead collapse remains its own brand moment. Session-bound game and brief routes stay unnamed, preserving the existing homepage startup on browser refresh rather than emitting an unresolvable URL.

The compatible 2.x `animations` line uses the app’s existing Flutter Material ThemeData. No parallel Material UI theme or renderer palette is introduced. Reference: https://pub.dev/packages/animations

## Verification

Contract tests cover all 16 saved games, conservation and exclusions, source identity, invalid receipts, tone invariance, stale-context rejection, shared chat/pins, reduced motion and phone/desktop article behavior. Browser checks cover back/scroll restoration, selected-depth handoff and chat submission. Golden coverage includes the attack study in light/dark and phone/desktop plus existing homepage, workspace and tactile snapshots. Text-scale checks exercise the study at 200% on a narrow phone.
