# Estate console × Material 3: the cross-reference

The board (`EstateConsole.dc.html` on the StateBlock canvas) is the spec for words, order and
proportions. Material 3 (`package:material_ui`, Google's implementation of m3.material.io) is the
guide for shapes, boldness, states and motion. Where the two disagree, the board's words and layout
win and M3 supplies the component behaviour underneath.

## Component mapping

| Board element | M3 component (material_ui) | Notes |
|---|---|---|
| Header row, 52 px, hairline below | Small top app bar (64 dp) compressed to the board's 52 px | `AppBar` is not used: the row holds seven controls, so it is a plain `Row` on the surface colour with a `Divider` under it |
| `ESTATE` mark, mono, 0.2 em tracking, accent | Typography label (`labelMedium` mono) | Colour = `colorScheme.primary` (the accent prop) |
| View group: three buttons, one pressed, some disabled | **Segmented button** (single select) | Selected = ink on paper inverted (board), 40 dp height → board 32; disabled segments keep their tooltip as the reason |
| Scope select, Region select (32 px, 6 px radius, mono text) | **Dropdown menu** (`DropdownMenu`, outlined text field style) | Scope's border takes the accent when it narrows the map |
| Search "Find by name, ID or IP" (36 px) | **Search bar** semantics on an outlined `TextField` | The full `SearchBar` is 56 dp and rounded 28; the board's 36 px field keeps M3's outlined text field shape (8 px radius) |
| "+ New" quick-changes menu (280 px, 10 px radius) | **Menu** via `MenuAnchor` + `MenuItemButton` | Runner caption "QUICK CHANGES · A FEW CLICKS" as a non-interactive menu header; last item separated by a divider opens the composer |
| Changes tray (420 px, 12 px radius, cards) | **Side sheet** (standard, docked, 256–400 dp) anchored under the button | Tray width 420 px on the board; cards = **Outlined cards** with the PR id in `labelMedium` mono |
| Right rail "LAYERS · LENS · FILTERS · MODE" | **Navigation rail** width (80 dp) is too narrow; the board's rail is a standard side sheet with **chips** (filter chips, single-select for lens/mode, multi for layers) | Chips are 32 dp, stadium shape |
| Map (services as symbols, readings, flows) | Custom `CustomPainter` canvas; M3 supplies only colour roles and the elevation of the selection halo | Motion grammar from the Motion boards |
| Map zoom (in, out, fit; `+ − 0`; the scale in percent) | **Filled tonal icon buttons** (`IconButton.filledTonal`, 32 dp, 18 dp icons) in a bottom-right column, `labelSmall` for the percentage | Pan and zoom are `InteractiveViewer`'s; the buttons zoom about the slot's centre; the default fit is to the board's width; a double-tap on a namespace box flies to it with `Easing.emphasizedDecelerate` (420 ms, jump under reduced motion) |
| Node strip (one card per cluster node above the map) | **Outlined cards** (`Card` with the theme's outline, the primary colour at 2 dp when selected) holding **Linear progress indicators** (`LinearProgressIndicator`, 6 dp, in `onSurface`; `error` under pressure) for memory and disk, an **Assist chip** (`Chip`, density −4) for the GPU arm, **Tooltips** on the chip, `titleSmall` name, `labelSmall` runners | Colour swatch per node from `EstateColors.nodes` (four mid-tone hues away from the accents); pressure flags and a non-ok net policy in `colorScheme.error`; the Ready dot in the estate's `ok` / `error` / `outline` |
| Node identity card | **Side sheet** body as the service's: `PanelHead`, a 2-column stat grid, runner captions, the alert box with **Outlined buttons** | No tabs: a node has no SLO, Reach, Access or Runbook |
| Status, selection and hover rings on a glyph | Colour roles only: `outline` ok, `tertiary` degraded, `error` failing, `outlineVariant` unknown; selection a 2.4 ring in `primary` with a 7% halo, hover 1.4 in `primary` | No dashed selection; the pulsing alert ring keeps the accent |
| Pod dots on a glyph | Drawn; **Tooltips** (`Tooltip`, 150 ms wait, above) on each dot: `pod · node` | Filled = ready, hollow = not ready, an accent tick = restarts |
| Tier bands (APPS · PLATFORM · CONTROL PLANE) | Drawn: a 3% `onSurface` wash, dashed 4 4, the label in the house caption (`labelSmall` metrics on the canvas) | Under the namespace boxes |
| Service sheet ("Service detail", sections with runner captions) | **Side sheet** (modal on narrow, standard on wide) with **list items** and **outlined cards** | Actions "FIX · OPENS A PULL REQUEST" = **Filled tonal button**; "DRY RUN" = **Outlined button** |
| ML workspace section (the Now tab of a node in namespace `ml`: Dagster locations, pools, runs, assets, schedules) | Runner captions (`PanelCaption`, `labelSmall`); the panel's **list rows** (`InkWell`, a hairline under each, `Semantics(link)`); **Chips** (`Chip`, density −4, shrink-wrapped, mono 8.5/500) for a run's or a check's status, coloured by role: ok → `onSurface` (the ink), running and LATE → `tertiary`, failed → `error` on an 8% `error` fill, queued and unknown → `outline` border with `onSurfaceVariant` text, cancelled → `outlineVariant`; **Tooltips** on the rows (run id, launcher, pool; an asset's group and run; a schedule's crons) and on the check chips; **Text button** "Open in Dagster ↗"; location states as mono runners (LOADED in `onSurface`, NOT DEPLOYED in `onSurfaceVariant`, ERROR in `error` only when deployed) | The chips say, they do not act: `ExcludeFocus`, and their word joins the row's link label (a bare chip is announced as an unchecked checkbox on the web); each is rebuilt on a font change so it measures in the loaded face |
| Runs table ("Show all" on an ml node) | The existing table (`TableView`), header **Outlined buttons** `Pods` / `Dagster runs` beside `← All services` | A failed run's STATUS in the table's accent; a row opens the run |
| Data lake section (the Now tab of a node in namespace `datalake`: Garage health, nodes, buckets with their prefixes and grants, pollers, endpoints) | Runner captions (`PanelCaption`, `labelSmall`); the panel's list rows without a tap (a hairline under each, **Tooltips** with the counts, versions, crons and jobs); a **Linear progress indicator** per node (6 dp on the `quiet` track) for its data disk's free share, drawn as the node strip draws its disks (`onSurface`; `error` under a tenth free; `outline` while the node is down); the ML section's status **Chips** (`MlStatusChip`) for each poller's last Job (SUCCEEDED → `onSurface`, RUNNING → `tertiary`, FAILED → `error` on an 8% fill), LATE (`tertiary`), SUSPENDED (`outlineVariant`) and TRANSITIONAL on the LAN endpoints (`outline`); the HEALTH status word in `error` unless healthy; UP / DOWN as mono runners (`onSurface` / `error`); each bucket's grants line in the house caption style (`labelSmall`) | Nothing is a link: the lake has no UI. The chips say, they do not act (`ExcludeFocus`, rebuilt on a font change) |
| Prefixes table ("Show all" on a datalake node) | The existing table (`TableView`), header **Outlined buttons** `Pods` / `Prefixes` beside `← All services` | Newest write first; no row is bad and none takes a tap (`InkWell.onTap` null) |
| Links out (Dagster, GitHub) | **Text buttons** with ↗ open a new tab (url_launcher through `ConsoleState.openLink`); the tray card's copy is a standard **Icon button** (`Icons.content_copy_outlined`, 16 dp, tooltip "Copy link") | No link is copied silently any more; a missing or refused link says so in the toast |
| "Since you left" (five numbered sections, night timeline) | **Bottom sheet** / **side sheet** depending on width, sections as **lists** with `headlineSmall` numbers | The night timeline 18:00–08:00 is a painter |
| Composer ("Open the composer", "Minimise composer") | **Docked full-width text field** with **Icon buttons** | Same anatomy as the chat composer on the Main board |
| Footer "READS FROM YOUR TOOLS · WRITES ONLY THROUGH PULL REQUESTS", "PERMALINK · …" | Typography (`labelSmall` runner) on the surface; permalink = **Text button** | No bottom app bar: the board's footer is text |
| Focus ring 2 px ink, offset 2 px | M3 focus indicator (`focusColor`) | Kept as drawn: visible on every control |

## Shape and boldness (owner ruling: M3 is the guide)

- Radii follow M3's shape scale mapped onto the board: extra-small 4 (menu items 6), small 8 (controls,
  groups), medium 12 (trays, cards 10), large 16 (sheets), full (chips, pills).
- Boldness: display in Newsreader 500, titles Archivo 600, body Archivo 400, runners IBM Plex Mono
  500 with wide tracking; never bolder than 600 in the shell.
- Colour roles: `surface` = ground `#fbfaf7`, `surfaceContainerLowest` = paper, `outline` = `#d9d5cd`,
  `outlineVariant` = `#e3dfd7`, `onSurfaceVariant` = muted ink, `primary` = the accent prop
  (`#c8412b` ember default, `#2f5f8a` sea, `#b0892f` brass). Health states use tonal fills with
  lightness differences, not hue alone (blue/orange over red/green where possible).
- States: hover/focus/pressed come from M3 state layers on every control (no bespoke hover CSS).
- Density: `VisualDensity.compact` because the board is a 1440×900 console, not a phone form.

## Motion

- M3 easing (`Easing.emphasized*`, `standard`) for shell transitions: tray and sheets slide with
  emphasized-decelerate 400 ms in, emphasized-accelerate 200 ms out; menus fade+scale 150 ms.
- The map's motion is the Motion boards' grammar (weather, front, orbits, phase portrait, borders),
  not M3: it is data, and stillness means "nothing changed".

## What M3 does not cover here

The map painter, the trace waterfall ("ONE REQUEST, HOP BY HOP"), the night timeline, and the phase
portrait replay are drawings; M3 supplies their colours, halos and the sheets they sit in.
