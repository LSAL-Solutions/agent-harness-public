# What-if: conversation and conditioned views

Implemented 18 September 2026. This is a separate full page under the existing **What if** destination, with the shared fade-through route transition and compact Quantlay header. It has a small **Pro / Max** badge following the latest product direction. The badge is presentation only; billing and entitlement enforcement are not connected.

Updated 20 September 2026: the empty page is now a working view with a model-state rail, a visible saved baseline and a run rail. The compact “Build around your team” heading replaces the former poster treatment. Desktop uses three columns; phones and enlarged type put the baseline first, then the input and run states. The existing composer, team/matchup tools, saved-view store and result readers remain connected.

The scene is an actual read-only forecast: it uses `TrajectoryPainter` on the identified `ExplorerBundle`, labels the full saved count separately from the 512 paths drawn, and uses the shared reference palette. Merely opening the page creates no draft context, result or run. The reference starts with the catalog’s shared lead game and follows the chosen team/matchup; hypothetical or unavailable contexts never borrow a different forecast.

Roster, usage, availability, conditions, opponent behaviour and claims show inherited, proposed or empty states. Editing a slot updates the existing input-change notes; presets use the same mechanism and require a named matchup. Notes are still proposals, never admitted changes. They survive local save/reopen, and resetting a slot returns it to inherited. The saved badge reflects the current draft and data mappings. Conversation text lives in the existing dock; only the current setup/draft tool and immutable result readers stay in the page.

`QuantlayWorkspaceTheme` supplies the shared column and field geometry. Typography, surfaces, spacing and corners use the existing theme roles. `QStateSlot` and `QDashedOutline` provide the reusable input/empty-result treatment; `QuantlayRenderPalette.reference` provides the quiet baseline ink. The existing run-proposal card is shared by the new run rail and the draft editor.

Run submission and weekly quota accounting remain unconnected. The rail therefore shows zero runs, “Nothing queued,” an unavailable budget, a disabled queue action and optional market comparison. Preparing or copying a request does not submit it. No sample budget, queue progress, new population or market quote has been invented.

## Working now

- Choose a focal team and an identified published opponent/week; add separately named hypothetical contexts. Relative team conditions preserve the focal team when home/away changes.
- Define winner, margin, combined-points or team-points conditions, including supported periods. Conditions use the existing full retained population and exact AND evaluation, rather than inferring probabilities from the 512 displayed paths.
- Open the published saved paths with their original digest, world, population and generation. Results own independent explorer controllers. Later edits cannot rename or mutate old result contexts. The existing trajectory renderer, checkpoint details, path selection/pinning and quick distribution are reused.
- Request supplementary distributions, profiles or tables without a simulation. Compare named results on the same combined final-points domain, identical bins and a shared 0–100% scale, with separately identified populations. Zero matches stay empty; no pooled probability is created.
- Name, save and reopen views on this device, including context, results, selected/pinned paths and presentation. Storage failure is reported; unreadable saved data is not overwritten. A draft survives leaving and returning through the application navigation.
- “Follow this team” saves a preference and reusable conditions. Users can add another context manually. Automatic weekly scheduling and new runs are future work.

## Bring your own data

Attach CSV/flat JSON or paste data, preview actual records, map fields, add source/context/units and choose an explicit missing-value policy. Limits: 512 KB, 2,000 rows, 40 columns. Quoted CSV commas/newlines are supported. Nested JSON, duplicate columns, incomplete records and malformed values are rejected rather than guessed.

Mappings cover identity, observation/availability clocks, measurement/value/unit and matchup context. They are **proposals**, not invented engine coordinates. The local review never claims admission or application to a tensor world. Proposals retain a content digest, mapping and context. Explicitly saving a view stores the mapping and the first five preview rows, not the original file. Files are never uploaded by this interface.

Input changes and data proposals require a separate new simulation. “Open unchanged baseline” is explicit and preserves all proposed changes in the draft. “Prepare run request” exposes the required context and a copyable `QuantlayConditionedRunProposalV1`; `execution` stays null and `status` stays `draft_not_submitted`. Run simulation is visibly unavailable while the harness is disconnected.

The harness must resolve identities/clocks, validate provenance/units/missingness, map only to registered tensor coordinates and supported operators, issue a reviewable world diff, and return a separately identified executed result. Do not treat a mapped CSV as an admitted world update. Full source data must be supplied again to a future authorized execution path; a preview is not the dataset.

## Tool UI and assistant boundary

The web build uses actual copied **Tool UI OptionList, DataTable and ApprovalCard** components, with their Zod validators, mounted through a small React/shadow-DOM bridge. Flutter supplies the theme, responsive width, action identity and dynamic measured height; native Flutter fallbacks remain usable if the web bridge is unavailable. `ResponseGrid` is the reusable intrinsic-height response layout.

The existing Flutter composer is now shared by game chat and What-if. Conversation turns, suggestions, saved threads, status, stop/retry and tool receipts use native Flutter state. **The assistant-ui React runtime and a language-model interpreter are not connected.** The current guide understands explicit team selections and a deliberately small set of exact saved-filter phrases. Uninterpreted requests remain visible and lead to editable controls; they are never presented as successfully understood free-form instructions.

Tool actions bind to the rendered card ID. Inputs are parsed before rendering; data cells are plain data, never instructions, executable formulas or HTML. Decision cards turn into receipts and earlier draft controls stop being editable. The backend can replace the guide with typed tool calls without replacing the composer, result identities or renderer.

References: [Tool UI](https://www.tool-ui.com/), [DataTable](https://www.tool-ui.com/docs/data-table), [OptionList](https://www.tool-ui.com/docs/option-list), [assistant-ui tool rendering](https://www.assistant-ui.com/docs/tools/tool-ui).

## Validation

- Full Flutter suite: **236 passed** after the concurrent game-layout changes settled. Focused What-if, theme, navigation, game chat and market checks: **43 passed**.
- Desktop and 390 px phone Playwright journeys: **2 passed**, including actual Tool UI option selection, the existing path renderer, presentation changes, local saving, native CSV file selection and desktop-table/mobile-card previews. No browser or Flutter runtime exceptions.
- Renderer and weather contract checks: **5 passed**.
- New feature paths: static analysis passes. A whole-tree analysis during concurrent edits reported nine style-only hints in the separate game/corner-column layout code; no compilation errors.
- Release build and existing LAN preview checked. The preview serves the conversation bundle at `http://[internal]/`.

The new tests cover draft/result separation, home/away mapping, exact retained counts, storage failures, original publication identity, parser/mapping semantics, complete mapping review and 200% text. Navigation tests now expect the dedicated What-if page instead of the former Ask modal. Existing chat still uses its original behavior through the shared composer.

Screenshots from the browser checks are under `test-results/what-if-start-*.png`, `what-if-result-*.png` and `what-if-byod-*.png`. Build output and screenshots remain local; nothing was deployed or pushed.


## Workspace treatment validation — 20 September 2026

- 18 focused controller and widget checks pass, including actual baseline identity, hypothetical-context fallback, preset staging, no execution, proposal replacement/reset, persistence, light/dark desktop-to-phone reflow, 200% type, and the existing result/composer/data journeys.
- Live-browser checks pass at 1440px light/dark and 390px light. Full edit → preset → save → prepare-request journeys pass at 1440px light and 390px dark, with no page or Flutter exceptions. Stored results remain empty after proposal edits and saving.
- Changed-source analysis passes. Review captures and the live-browser scripts are in `/tmp/quantlay-what-if-review/`; the dev server remains running.
- A broader existing game-adaptation run still fails four game-only checks (the removed carousel locator, enlarged game chat, resized market detail, and enlarged game actions). Those checks do not use the What-if workspace. The focused What-if adaptation case passes at 320×568, 844×390, 600×800 and 390×844 with 200% type. The whole-feature style guard also flags an existing typography override in `mechanical_space.dart`; the new workspace uses inherited type roles. This treatment does not change those game components.


## Shared site theme and interior navigation — 20 September 2026

What if and What happened share `QPageMasthead` and `QPageFrame`: the same responsive title role, metadata eyebrow, inset surface, inner padding, page margins and gap to the next panel. “Pro / Max” uses the eyebrow above What if. Both pages use the same panel/well surface ladder, typography roles, shape scale and spacing as the rest of the site. The reference guides the workspace arrangement only; its colors are not copied into the page. Saved-view, error, badge and conversation treatments inherit their type and corners as well. The game page’s existing schedule now appears directly below navigation through `InnerGamesBar`; opening a game uses the shared explorer and leaves the What-if draft intact.
