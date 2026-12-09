# SPEC — Mobile / compact: Game of the week page, and the hero slot of The week page

**This is a layout and mechanics specification.**

Read these three sentences before anything else:

1. **Text is locked.** Every string on this page already exists and is correct. Do not write, rewrite, shorten, expand, reword, re-punctuate or "improve" any copy. Do not add labels, helper text, captions, tooltips, empty-state sentences or button text. If a slot below needs a string that does not exist in the codebase, leave it empty, render the fallback glyph given in this spec, and list it in your report.
2. **Theme is owned by the site.** Do not introduce colours, fonts, font families, weights, radii tokens, shadows or accent values. Use the existing theme tokens exactly as the desktop build uses them. Where this spec gives a pixel value it is a *layout* value (size, spacing, position, reserve); where it names a colour or type role it means "the token the site already uses for that role".
3. **Scope is compact only.** Everything here applies at `max-width: 767px`. At 768px and above this page must be pixel-identical to main. If a change cannot be contained inside that breakpoint, stop and report it.

You are implementing **mechanics and primitives**. Nothing else.

---

## 1. Target

- Route: the Game of the week / Games page (`#/games?game=…`).
- Reference viewport: **390 × 844**. Must also pass at 360 × 740 and 430 × 932.
- Reference build: the screenshots supplied with this spec.

---

## 2. Defects this spec fixes

Implement against these. Each has a mechanic below.

| # | Defect | Mechanic |
|---|---|---|
| D1 | The selected-game pill overlaps the app bar and the page title | §4.2 sticky stack + reserve |
| D2 | The hero card stretches: a large empty gap sits between the number and the button | §5.3 card height is content, not fill |
| D3 | Page content renders underneath the fixed action bar; the fan and the market list are cut | §4.6 bottom reserve |
| D4 | The fan renders nearly empty and its axis labels collide | §5.5 fan panel sizing + label band |
| D5 | `if it holds · 0.0%` renders where there is no selection | §5.7 no-value state |
| D6 | The market list is cut mid-row with no indication of how many remain | §5.7 row count + overflow line |
| D7 | The scene band renders as a separate block above unrelated content | §5.4 scene is the top of the hero card |
| D8 | The fan has no name: it opens with provenance while the block below it opens with a kicker | §5.5 kicker row |
| D9 | Every block below the fold is a partial block; the page is a long scroll with no index | §3.11 + §5 collapsed sections |
| D10 | In dark, the sticky stack and the cards read as one surface; the app bar has no edge and content appears to bleed into it | §4.8 surface separation |
| D11 | Page copy is rendering inside the sticky stack, so a sentence about the week stays pinned to the top of the window | §4.8 only chrome is sticky |

---

## 3. Primitives

Build these as components. Names are suggestions; the structure is not.

### 3.1 `AppBar`
- Height **54**. Full bleed. Sticky, `top: 0`.
- Children: brand mark (left), existing icon buttons (right), unchanged in number and order.
- Each icon button: **44 × 44** target, ≥ 12 between targets.
- The brand mark renders at a height of **22**. Do not change the mark.

### 3.2 `TickerBar`
- Height **44**. Full bleed. Sticky, `top: 54`.
- Horizontally scrollable, `overflow-x: auto`, no wrap, bleeds off the right edge.
- Left inset **18**, right inset **0** (content runs to the edge so the cut is visible).
- Items keep their existing content. The selected item keeps its existing selected treatment.
- **Must not** be absolutely positioned over anything. It is in the sticky stack, not floating.

### 3.3 `PageTitleRow`
- Height **76**. Padding `14 18 0 18`.
- Row 1: existing kicker string, single line, no wrap.
- Row 2: flex row, `align-items: center`, `justify-content: space-between`:
  - the existing page title, type role = page title, size **30**, line-height 1.1
  - `InfoButton` (§3.4)

### 3.4 `InfoButton`
- **34 × 34** circle, 1px border in the existing hairline token, centred glyph.
- `aria-label` = the existing walkthrough string. If that string does not exist, leave `aria-label` empty and report it.
- Tap opens `Sheet` (§3.9) at 50%.
- **Replaces** the full-width walkthrough row. Remove that row from compact. Do not delete it from desktop.

### 3.5 `SceneBand`
- Height **132**. Radius = existing card radius. Clipped.
- Renders inside `HeroCard` as its first child — it is not a standalone block.
- Content, all existing:
  - away mark + away abbreviation, left
  - home abbreviation + home mark, right
  - one condition line, bottom-left, existing string only
- **Does not render** on compact: stadium name, kickoff datetime, numeric weather string. Move those to `Sheet` (§3.9) opened from the scene's existing info control. Do not delete them from desktop.
- Marks render at **28**, abbreviations at type role = scene label.

### 3.6 `HeroCard`
- Width = `100% - 36` (18 each side). Radius and surface = existing card tokens.
- `height: auto`. **Never** `flex: 1`, `height: 100%`, `justify-content: space-between` or a fixed height. D2 is caused by a fixed-height card distributing space; the card is exactly as tall as its content.
- Children, in this order, each separated by **12**:
  1. `SceneBand` (§3.5) — full bleed inside the card, no padding above it
  2. body padding starts here: `16 20 20 20`
  3. headline — existing string, type role = card headline, size **26**, line-height 1.16, max **3** lines
  4. number row — existing number + existing meta string, baseline aligned, gap 10
  5. `PrimaryAction` (§3.7)
- Total rendered height target **372**. If content exceeds 372, do not truncate and do not shrink type: render it and report the overflow.

### 3.7 `PrimaryAction`
- Height **44**, full card width, radius = existing button radius.
- Label = the existing button string. Exactly one per card.

### 3.8 `SectionGap`
- **20** between top-level blocks. No other vertical gap value is permitted between blocks.

### 3.9 `Sheet`
- Bottom sheet. Two heights only: **50%** and **60%** of viewport height.
- Drag handle **38 × 4**, centred, 12 from the top of the sheet.
- Scrim over the page beneath at the existing scrim token.
- Dismiss: swipe down, tap scrim, or the sheet's own action. No close X.
- One sheet at a time. A sheet never opens another sheet.
- Content is existing content only, relocated. No new copy.

### 3.10 `ActionBar`
- Fixed, `bottom: 0`, height **64**, full bleed.
- Contains the existing controls in their existing order.
- The selection chip renders **only when a selection exists**. When none exists the chip is absent — not zero, not empty, not disabled.

---

### 3.11 `SectionRow`
The collapsed form of a secondary block. Used for every block below the fan.

- Collapsed height **56**. Width `100% - 36`. Surface and radius = existing card tokens.
- It is a `<button>` with `aria-expanded` and `aria-controls`. The whole row is the target.
- Contents, one line, no wrap:
  - left: the block's existing kicker string, in the existing kicker type role
  - right: the block's **summary value** — an existing number already rendered inside that block, plus its existing unit string. Never a chevron alone, never a count of items invented for this row.
  - a disclosure glyph at the far right, existing icon only
- Expanded: the row header stays in place at 56 and the block's content renders beneath it, inside the same surface, with the block's own internal padding.
- **One open at a time.** Opening a row closes the previously open one.
- Height animates over **240ms**. The header does not move during the animation. On open, the page scrolls so the header sits directly beneath the sticky stack.
- `prefers-reduced-motion: reduce`: no height animation, no scroll animation. State still changes.
- Open state resets when the selected game changes. It persists while the reader stays on the same game in the same session.

## 4. Mechanics

### 4.1 Breakpoint
All of the above applies under `@media (max-width: 767px)` or the equivalent compact branch. No shared default may change.

### 4.2 Sticky stack and reserve
- `AppBar` and `TickerBar` are one sticky stack totalling **98**.
- The scroll container has `padding-top: 98`.
- Fix D1 by reserving this height. **Do not** fix it with `z-index`, negative margins or absolute positioning.

### 4.3 Title collapse
- On scroll past **40**, the `PageTitleRow` title animates to a **44** bar directly beneath the sticky stack containing the same title string at size **17** and the `InfoButton`.
- The string does not change. Nothing else animates.
- Under `prefers-reduced-motion: reduce`, the collapse happens without transition.

### 4.4 First screen
At 390 × 844 the bottom edge of `PrimaryAction` must be visible without scrolling, and the first **20** of the next block must be visible above the `ActionBar`.

Budget, summing to 844: system 59 · AppBar 54 · TickerBar 44 · PageTitleRow 76 · HeroCard 372 · peek 20 · ActionBar 64 · browser chrome 93 · remainder 62 absorbed by the peek.

### 4.5 Scrolling
- The page body scrolls. Individual blocks do not scroll horizontally except `TickerBar` and `MarketList` (§5.7).
- No horizontal scrollbar on the body at any width in range.

### 4.6 Bottom reserve
The scroll container has `padding-bottom: 64`. No content renders beneath `ActionBar` at any scroll position, including the last row of the last block. This is D3.

### 4.7 Disabled on compact
- The fan brush is **disabled**. Do not render brush handles or the selection window. The existing saved selection, if any, renders as the chip in `ActionBar`.
- Hover-only content does not render.
- Desktop two-column arrangements stack.

---

### 4.8 Surface separation

The sticky stack must read as a different surface from the content scrolling beneath it, in every theme. This is a token-assignment rule, not a colour decision — introduce no new values.

- The sticky stack (`AppBar` + `TickerBar`) renders on the **page ground token**. It is fully opaque. It never uses the card surface token, never a transparency, never a blur.
- The stack carries a **1px bottom border in the existing hairline token at all times** — not only once scrolled. That edge is what separates it from a card passing underneath.
- Cards render on the **card surface token**, which is one step off the ground. A card must never share a surface token with the stack.
- **No shadow on the stack.** Separation is tone plus hairline, matching the site's existing rule that tonal elevation and shadow are never used together.
- If, in any theme, the page ground token and the card surface token resolve to the same value — or to values within about 2% of each other — that is a theme defect. **Report it. Do not fix it by inventing a colour, darkening one side, or adding a shadow.**
- Nothing about the stack changes on scroll except the title collapse in §4.3. No blur-in, no fade-in, no colour change, no growing shadow.
- Content scrolls beneath the stack. The container's `padding-top` equals the stack height (§4.2) so that at rest nothing is hidden behind it.

**Only chrome is sticky.** `AppBar` and `TickerBar` are the entire sticky stack. Any page copy currently rendering inside it — a sentence about the week, a status line, a caption — belongs in the scroll container as page content and must move there. A sentence pinned to the top of the window while the reader scrolls past unrelated blocks is chrome pretending to be content.

## 5. Page composition

Render in this exact order. Every gap between top-level blocks is `SectionGap` (20).

**Always open — never collapsible:**

1. `AppBar`
2. `TickerBar`
3. `PageTitleRow`
4. `HeroCard` — scene variant (§3.6)
5. `FanPanel` (§5.5)

**Collapsed by default — each wrapped in a `SectionRow` (§3.11), one open at a time:**

6. `ShapePanel` (§5.6) — summary value: the existing selection count and its existing unit string
7. `MarketList` (§5.7) — summary value: the existing count of priced markets
8. any further block on this page, same treatment

Then:

9. bottom reserve 64
10. `ActionBar` (fixed)

The hero card and the fan are the page. They are never collapsed, never behind a row, and never closed by opening something else. Everything below them is an instrument a reader chooses to open.

### 5.5 `FanPanel`
- Width `100% - 36`. Height **308**, composed as: kicker **20** · meta line **20** · chart **240** · axis label band **28**.
- The kicker renders the existing desktop string for this chart, in the same type role and position as `ShapePanel`'s kicker. The two panels must open identically; a named chart beside an unnamed one reads as two different kinds of object.
- The run identifier does **not** render on compact. It is provenance, not a heading. Move it to the panel's `Sheet`. Do not delete it from desktop.
- The chart renders into a container with an explicit width and height. D4 is a sizing failure: the chart must not rely on a parent with indeterminate height.
- Axis labels: the four existing time labels sit in the 28 band, evenly distributed, `text-align: center` on equal-width columns. They may not overlap; if a label would collide at 360 width, reduce the count to the first and last and report it.
- The existing threshold label renders at the right edge of the chart, inside the chart bounds.
- Left axis values keep their existing strings at the chart's left inset.

### 5.6 `ShapePanel`
- Width `100% - 36`. Height **200**: legend **20** · chart **140** · axis labels **20** · padding 20.
- Both existing series render. Legend uses the existing strings.
- The caption line does **not** render on compact. Do not delete it from desktop.

### 5.7 `MarketList`
- Width `100% - 36`.
- Header row **20**, then rows at **36** each, one hairline between rows, no fill and no radius per row.
- Render **5** rows, then one overflow line showing the count of remaining rows using the existing count string pattern. The list scrolls inside its own container; the page does not scroll to reveal it.
- Columns per row: market name (flex), then the existing value columns right-aligned.
- **No-value state (D5):** where a value does not exist for a row — no price, no conditional because no selection — render **`—`**. Never `0.0%`, never `0`, never an empty cell. Do not author a sentence to explain it.
- **Empty column rule (D6 support):** if a column has no value for every visible row, that column does not render for this table. Its header does not render either.
- Priced rows sort above unpriced rows. Sorting is the only reordering permitted; do not filter rows out.

---

## 6. What you must not do

- Do not change, add or remove any user-facing string.
- Do not change any colour, font, weight, radius token, shadow or accent.
- Do not add an empty state sentence, a placeholder, a skeleton, a spinner, a toast or a badge.
- Do not add a second primary action to any card.
- Do not add chevrons, scroll hints, bounce or parallax.
- Do not introduce a new component library, icon set or animation library.
- Do not modify anything that renders at 768px or above.
- Do not "tidy" adjacent code outside the compact branch.

---

## 7. Acceptance

Verify at 390 × 844, 360 × 740, 430 × 932.

1. Bottom edge of the hero's `PrimaryAction` visible without scrolling; 20 ± 4 of the next block visible above `ActionBar`.
2. Nothing overlaps the app bar, the ticker or the page title at any scroll position.
3. No content renders beneath `ActionBar`, including at the bottom of the page.
4. The hero card has no gap larger than 12 between its internal children.
5. The fan renders visible paths, filling its 240 band, with non-overlapping axis labels.
6. No cell anywhere renders `0.0%` where the underlying value is absent; all such cells render `—`.
7. The market list shows 5 rows and a remaining count, and scrolls within its own container.
8. No horizontal body scrollbar at any width 360–767.
9. Every interactive target ≥ 44 tall, ≥ 12 apart.
10. With every section closed, all `SectionRow` headers are reachable within one screen of scrolling from the top of the fan.
11. Opening a row closes the previously open row; the opened header lands directly beneath the sticky stack; the header does not move during the animation.
12. Every `SectionRow` shows a real number on its right, sourced from inside that block — none shows a chevron alone.
13. In both light and dark, the sticky stack is visibly a different surface from the card beneath it, and its bottom hairline is present at rest as well as when scrolled.
14. Nothing but `AppBar` and `TickerBar` is sticky. No sentence of page copy remains pinned while the body scrolls.
15. Screenshot diff at 768 and 1440 against main: zero pixel difference.
16. Full-text diff of user-facing strings against main: zero differences.

---

## 8. The week page — hero slot and ordering

This section applies to The week page only. It uses the primitives defined in §3. The rules in §0 still hold with one exception, stated in 8.3.

### 8.1 The condition

`hasCurrentFeature` = the current week's featured game has saved forecasts available. Use the same condition that already governs the existing "next week's games will appear…" string. Do not introduce a new flag; if that condition is not exposed, report it rather than inferring one.

### 8.2 Two states

**State A — `hasCurrentFeature` is false.** Nothing is saved for this week yet.

1. `AppBar` · `TickerBar` · `PageTitleRow`
2. `LastWeek` (§8.3), open
3. remaining blocks
4. bottom reserve 64 · `ActionBar`

No Game of the week card renders. Do not render an empty one, a placeholder or a skeleton.

**State B — `hasCurrentFeature` is true.**

1. `AppBar` · `TickerBar` · `PageTitleRow`
2. `GameOfTheWeekCard` (§8.4), open, never collapsible
3. `SectionGap`
4. `LastWeek` (§8.3), collapsed into a `SectionRow` (§3.11)
5. remaining blocks
6. bottom reserve 64 · `ActionBar`

### 8.3 `LastWeek`

- **One copy change, supplied by the product owner:** the existing block heading "Week 1 results" is replaced by **"Last week"**. This is the only string anywhere in this document that may change, and it is a rename, not a rewrite. Every other string in the block — the sub-line, the toggle labels, the caption, the card contents — is unchanged.
- The four count tiles render **inside** this block, beneath its heading. They do not render above the hero in either state, and they are not a separate top-level block.
- Order inside the block: heading · existing sub-line · existing toggle · tiles · the results strip · existing caption.
- Collapsed summary value in state B: the existing "unusual" count with its existing unit string.

### 8.4 `GameOfTheWeekCard`

- The same primitive as the Game page hero, `HeroCard` scene variant (§3.6), with the same internal order and the same height rules.
- Uses the existing Game of the week strings. Do not substitute the Game page's strings for them.
- Its action opens the game.

### 8.5 Transition

- When `hasCurrentFeature` flips true, `LastWeek` moves below the hero and collapses. The only animation is the standard 240ms collapse from §3.11. The page does not scroll itself on the change, and nothing else reorders.
- When the reader changes week manually, the same two states apply to the week they selected.

### 8.6 Defect on this page

| # | Defect | Mechanic |
|---|---|---|
| D10 | The toggle shows one mode selected while the caption beneath describes the other | The caption is written by the active toggle. Both strings already exist; render the one matching the active mode. |

### 8.7 Resolve before building — do not choose for us

When the current week has recorded finals but has not finished, does this block show the current week or the previous one? This spec assumes it always shows the **most recently completed** week and keeps the "Last week" label. If that assumption is wrong, stop and report rather than picking a behaviour.

---

## 9. Report

List: files touched; any slot where a required string did not exist; any block that exceeded its height target; any change you had to make outside the compact branch and why; anything in §5 you could not implement without new copy or a new token.
