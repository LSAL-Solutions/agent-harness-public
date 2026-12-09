# Study guide format (`axis.study-guide/v1`)

Each study guide is one folder in `data/guides/`:

```
data/guides/<id>/guide.json
data/guides/<id>/images/<file>.png|jpg|webp|gif
```

Guides arrive these ways:

- **From photos, the main way:** **Grown-ups → Add from photos**. The app saves a draft (below), and the server's guide writer reads the photos and writes the guide (docs/MODELS.md; the same steps as the `guide-from-photos` skill).
- A grown-up makes one in the app: **Make one by hand** opens the guide builder (no JSON: a form per question, with a live preview).
- A generator (a weekly local model, or Claude with the `study-guide` skill in `.claude/skills/`) writes this JSON and either drops the folder in (home server: the server re-reads `data/guides/` on every request, no restart) or sends it with `PUT /api/guides/<id>` (accounts: a grown-up's sign-in).
- The examples in `.claude/skills/study-guide/examples/` show every part type in use.

The app checks every guide when it loads it (`StudyGuide.validate` in `lib/model/guide.dart`) and refuses a broken one with a message saying why. `docs/guide.schema.json` is the same contract as a JSON Schema; validate generated output against it before writing the file.

## The whole document

```json
{
  "schema": "axis.study-guide/v1",
  "id": "week-41-fractions",
  "title": "Fractions on a Number Line",
  "subtitle": "One short sentence about what this week is for",
  "subject": "Math",
  "week": "2026-W41",
  "due": "2026-10-09",
  "createdAt": "2026-10-04T12:00:00Z",
  "author": "local-model",
  "directions": ["Read each question.", "Show your thinking in “I know because…”."],
  "images": { "<image-id>": { … } },
  "sections": [ { "id": "…", "kind": "learn", "kicker": "Part 1", "title": "…", "note": "…", "questions": [ … ] } ]
}
```

| Field | Rule |
|---|---|
| `id` | Lowercase letters, digits and dashes, at most 64 characters. Must equal the folder name. Use a new id each week. |
| `subject` | Sets the icon: Geography, Social Studies, Math, Reading, ELA, Science, Spelling, Vocabulary or History. |
| `week` | ISO week (`2026-W41`, weeks start on Monday). Her week shows the guides set for the current calendar week, then any from earlier weeks she hasn't turned in. Later weeks show under "Coming up". |
| `due` | The day it's due, `YYYY-MM-DD`. Usually the Friday of its week. Shown as "Due Fri, Oct 9", "Due today", or "Late" once it passes, until she turns it in. |
| `directions` | Short strings. `**bold**` works here and in every prompt. |
| `source` | Optional: where the guide came from (a worksheet file name or a short note). |
| `approvedAt` | Leave it out. The app writes it when a grown-up taps **Approve & send** in Grown-ups. While "Approve guides before she sees them" is on, a guide without it waits for that OK. |
| `archivedAt` | Leave it out. The app writes it when a grown-up takes a guide off her week (her answers are kept). |
| `draft` | Only on a guide still being written from photos: `{"status": "new" \| "writing" \| "failed", "photos": ["photo-1", …], "notes": "…", "error": "…"}`, with no sections yet and the photos in `images`. She never sees a draft. Whoever writes the guide replaces it with the finished guide (same `id`, no `draft`). |

## The standard layout

Every guide reads the same way, so she always knows where things are:

| Section | `kind` · `kicker` · `title` | What goes in it |
|---|---|---|
| 1 | `learn` · `Part 1` · `Learn it` | Notes (`remember`, `tip`), pictures, and maps, charts, graphs or number lines in `show` mode: what she reads first. |
| 2 | `practice` · `Part 2` · `Practice` | The questions. |
| 3 | `show` · `Part 3` · `Show what you know` | Explaining ("I know because…"), a map check, a spelling test. |

`kind` (optional) says what a section is for, whatever its title: `learn`, `practice` or `show`. Grown-ups' learning
stats count Practice and Show what you know parts apart by it. A guide that leaves it out is read from the layout:
the section's id (`learn`, `practice`, `show`), else its title (`Learn it`, `Practice`, `Show what you know`, in any
case), else its kicker (`Part 1`, `Part 2`, `Part 3`). Leave it out of a section that is none of the three (a
spelling-only guide's words). The guide writer writes it.

Leave out a section that would be empty. A spelling-only guide is one section (`Spelling` · `This week's words`). Number the questions straight through (`1`, `2`, `3`… across sections). Inside a question the order is always: title, `intro`, pictures, then parts. Maps, charts, graphs and number lines are parts, so they sit wherever the question needs them: first as something to read, or as the thing she answers on.

## Images

Images live in one registry. Questions and drawing parts refer to them by id.

```json
"images": {
  "us-states": { "src": "images/us-states.png", "alt": "Map of the U.S. with state names", "caption": "United States", "credit": "Author · CC BY-SA 3.0 · Wikimedia Commons" },
  "class-map": { "src": null, "slot": "Photo of the class Southeast map", "alt": "The class map", "caption": "Class map" }
}
```

- `"src": null` plus a `slot` makes a **photo slot**. She sees "a picture goes here". A grown-up fills it from **Grown-ups → ⋮ → Pictures & photo slots**, and can use a phone camera.
- Always write `alt`, a sentence describing the image for screen readers.
- Images under CC BY or CC BY-SA must carry a `credit`.
- A guide can carry its own map the same way: an entry whose `src` is a `.map.json` file made with `tool/maps/build_maps.py` (`"towns": { "src": "images/wake-towns.map.json", "alt": "Towns of Wake County" }`). A `map` part names it by its id (`"map": "towns"`).
- Keep images at most about 1800 px wide and under about 700 KB.

## Questions

```json
{ "id": "q1", "number": "1", "title": "Pacific Coast States", "intro": "optional text", "images": ["us-states"], "parts": [ … ] }
```

`number` is optional. Leave it out for unnumbered checks such as "Spelling and Map Check".

## Parts

Every part needs an `id` that is unique within the whole guide. Answers and the grown-up's marks are keyed by it, so the convention is `q3.a`, `q3.because` and so on. Optional on any part:

- `label`: the letter badge (A, B…).
- `hint`: a tip shown under the part.
- `key`: the suggested answer. Only the grown-up's review screen shows it.

| `type` | Extra fields | What she does | Saved value |
|---|---|---|---|
| `text` | `lines` (1 = short, 2+ = paragraph), `style: "because"` | Types an answer. `because` shows the pink "I know because…" card. | string |
| `list` | `count` | Fills numbered blanks. | string list |
| `choice` | `options` (required) | Taps one pill. | string |
| `check` | `style: "task"`, `label` = the tick text | Ticks a "Map work" card. | bool |
| `number` | — | Types digits. | string |
| `fill` | the prompt contains one or more `{{blank}}` | Fills blanks inside a sentence. | string list |
| `pick` | `from` = id of a `list` part, `count` | Circles items from her own earlier list. | string list |
| `table` | `columns`, `rows: [{ id, cells: [{text}, {input: "text"}, {input: "choice", options}] }]` | Fills cells. | map of `"rowId:cellIndex"` to string |
| `draw` | `background` = an image id, `compass`, `grid` or `blank`; optional `stamps: [{id, shape, label}]` (shape: `star`, `dot`, `triangle`, `square`, `heart`); optional `colors` (hex) | Draws with crayons and a highlighter, and places labelled stamps. | `{strokes, stamps}`, coordinates 0–1 |
| `note` | `tone`: `remember`, `clue` or `tip` | Reads it. Nothing to answer. | — |
| `spell` | `words: [{word, sentence}]` (a plain string is a word with no sentence) | Taps the speaker for each word: the voice says the word, the sentence, then the word again. She types it (autocorrect off). The review marks each word right or not. | string list |
| `map` | `map` (below); optional `mode: "show"`, `focus`, `highlight`, `labels`, `legend`, `colorBy: "group"` | Taps places (or picks a colour from the `legend`, then taps), or just looks (`show`). "Pick from a list" does the same without the map. | region ids; with a legend, region id → legend label |
| `chart` | `chart`: `bar`, `line` or `pie`; `data: [{label, value}]`; optional `mode: "fill"`, `xLabel`, `yLabel`, `max`, `step` | Reads it, or (bar and line, `mode: fill`) drags each bar or point to its value. With `fill`, `data` is the answer key and isn't shown. | label → number |
| `graph` | `x: [min, max]`, `y: [min, max]` (at most 40 wide); optional `points: [{label, x, y}]`, `connect`, `count`, `mode: "show"` | Taps grid crossings to plot `count` points (lettered after the given ones), or types x and y. | `[[x, y], …]` |
| `numberline` | `min`, `max`, `step` (numbered ticks, at most 40), `ticks` (small ticks per step: 4 = quarters), `fractions`; optional `marks: [{label, value}]`, `count`, `mode: "show"` | Taps the line to mark `count` numbers (snapped to the nearest tick), or reads the marks. | number list |

### Maps

`map` is one the app ships, or one the guide brings:

| `map` | What | Regions (`id`) | Groups (for `focus` and `colorBy`) |
|---|---|---|---|
| `us-states` | The 50 states and DC, with Canada, Mexico, the Great Lakes, Alaska and Hawaii insets | postal codes: `NC`, `WA`… | `Northeast`, `Southeast`, `Midwest`, `Southwest`, `West` |
| `world` | Countries | ISO codes: `US`, `BR`, `FR`… | the continents |
| `continents` | The seven continents and the oceans | `africa`, `antarctica`, `asia`, `europe`, `north-america`, `oceania`, `south-america` | — |
| `counties-nc` | North Carolina's 100 counties, with the states around | FIPS codes (`37183` is Wake); names like `Wake` | — |
| an image id | A map the guide carries: an entry in `images` whose `src` is a `.map.json` file made with `tool/maps/build_maps.py` (see docs/MAPS.md and the `guide-maps` skill) | whatever the file says | whatever the file says |

`focus` zooms to regions or groups (`["West"]`, `["NC", "SC", "VA"]`); only those can be tapped and the rest are greyed. `highlight` colours regions in for her. `labels: true` writes the names that fit (zooming shows more). `colorBy: "group"` colours every region by its group, with a legend (`show` mode: the regions of the U.S., the continents). For a map answer, write the `key` as names (`"Washington, Oregon, California"`).

### Writing for a 9-year-old (rules for the generator)

- Keep instructions to **12 words or fewer** per sentence and use the vocabulary from her class.
- End every question with an "I know because…" part (`type: text`, `style: because`, `lines: 2`) so she shows evidence.
- Use `choice` only when the original worksheet offered the options. Otherwise use `text`: writing the answer is the practice.
- Use a `key` for every answerable part. It's what makes reviewing quick.
- Ask for a photo slot (`src: null`) whenever the class's own materials matter, for example "use your class map".
- Use a `map` part instead of a picture of a map whenever she has to find, pick or colour places: she answers on it, and the grown-up sees her picks.
- When a question asks for two or more things about each item (the subject and the predicate of a sentence; the noun, verb, adjectives and adverb in it), use one `table`: a row per item (the item in a `{text}` cell), a column named for each thing asked, and an `{input: "text"}` cell under each. She gets a card for each item with a labelled box for each thing. Don't put them in one `text` part. Write the `key` as each row's answers, named ("1. Subject: The brown dog. Predicate: barked."). `.claude/skills/guide-from-photos/examples/w43-fix-subjects-and-adverbs.json` shows it.
- Use `chart` with `mode: fill` when the worksheet asks her to make a graph from a table or tally; put the numbers in the `intro` or a `table` part, never in the chart.
- Use `numberline` for fractions and decimals on a line (`ticks` 2, 3, 4, 6, 8 or 10 with `fractions: true`), and `graph` for coordinates.
- Spelling: the words in the class's order, each with a short sentence that uses it the way the class does. Don't put the words anywhere she can see them.

## Answers and reviews (written by the app, not by hand)

| File | Contents |
|---|---|
| `data/answers/<id>.json` | Her sheet: `values` (keyed by part id), `status` (`draft`/`turnedIn`), `round`, `updatedAt`; `pasted` (part id → characters pasted into a written answer at once) and `grade` when she turned it in. |
| `data/reviews/<id>.json` | The grown-up's `marks` (`good`/`retry` plus an optional note per part), `notes` per question, `overall`, `sticker`, `round`, and `reviewedAt` (set once sent). |
| `data/history/<id>/round-N-*.json` | A copy of every turned-in round. |
| `data/checks/<id>.json` | The answer checker's readings of her latest turned-in round: `ratings` keyed by part id (completeness, understanding, own words, each with whether the model was `sure`, plus why an answer may not be in her own words), `round`, `status`. Written only by the server; grown-ups see it in the review (docs/MODELS.md). |

If the generator wants to see how she did before writing next week's guide, it can read these.
