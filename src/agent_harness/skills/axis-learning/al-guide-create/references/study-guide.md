---
name: study-guide
description: Write a weekly Axis Learning study guide (axis.study-guide/v1 JSON) from schoolwork — the standard layout (Learn it · Practice · Show what you know), every part type including spelling read aloud, maps, charts, coordinate grids and number lines, week and due date — then validate and preview it. Use when asked to make, convert, fix or check a study guide for the Axis Learning app (axis-study repo), or when a weekly generator needs the guide rules.
---

# Writing an Axis Learning study guide

A guide is one JSON file the app renders for a student (K–12: match the learner's
grade, set in Grown-ups) and a grown-up reviews. Most guides start as **photos** a
grown-up adds in the app: for those, follow the **guide-from-photos** skill first
(research what the photos are and what they call for), then this one for the
format. Grown-ups can also build guides in the app; this skill is for harnesses and
generators that write them, so they come out the same way every time.

The contract: `docs/GUIDE_FORMAT.md` (every field), `docs/guide.schema.json`
(JSON Schema), `lib/model/guide.dart` (`StudyGuide.validate`, what the app
refuses). Worked examples are in `examples/` next to this file:

| Example | Shows |
|---|---|
| `w41-fractions-on-a-number-line.json` | Math: a number line to read and one to mark, a bar chart she fills in, a coordinate grid she plots on, choice, fill-in, "I know because…" |
| `w41-regions-of-the-united-states.json` | Geography: a U.S. map coloured by region, tapping states, colouring with a legend, North Carolina counties, the continents |
| `w41-spelling-unit-5.json` | Spelling: words read aloud with sentences, then using a word |

## Steps

1. **Read the source** (worksheet photo or text, the class's word list, the
   teacher's notes). Keep the class's own words, order and question numbers where
   they exist.
2. **Fill in the header.** `id` = `w<week number>-<slug of title>` (lowercase,
   dashes, ≤ 64 chars, unique). `week` = the ISO week it's for (`2026-W41`, weeks
   start Monday). `due` = the day it's due (`YYYY-MM-DD`, usually that week's
   Friday; the test day for a test review). `subject` is one of Math, Reading,
   Writing, Spelling, Vocabulary, Science, Social Studies, Geography, History.
   `subtitle` = one sentence on what the week is for. `source` = where it came
   from. Never write `approvedAt` or `archivedAt`.
3. **Lay it out to the standard** (leave out a section that would be empty):
   - `Part 1` · `Learn it` (`"kind": "learn"`): notes (`remember`, `tip`) and
     anything to read first, including maps, charts, graphs and number lines
     with `"mode": "show"`.
   - `Part 2` · `Practice` (`"kind": "practice"`): the questions.
   - `Part 3` · `Show what you know` (`"kind": "show"`): explaining, a map check,
     a spelling test.
   - Spelling-only: one section, `Spelling` · `This week’s words`
     (`"kind": "practice"`).

   Every section says its `kind`: learning stats compare practice with new
   questions (`show`) by it.

   Number questions straight through (`"number": "1"`, `"2"`… across sections).
   Inside a question: `title`, optional `intro`, optional `images`, then `parts`.
4. **Pick each part** with the table below. Part ids are `q<n>.<letter>` and
   `q<n>.because`, unique in the guide. Give letter `label`s (`A`, `B`) only when a
   question has two or more answer parts. Give every answerable part a `key`.
5. **Validate and look at it** (below). Fix every error; don't loosen the rules.
6. **Deliver** (below).

## Choosing parts

| She should… | Part |
|---|---|
| write a word or a sentence | `text` (`lines: 1`, or 2–6 for sentences) |
| explain how she knows | `text` with `style: "because"`, `lines: 2` — end most questions with one |
| pick one of the worksheet's options | `choice` (only when the worksheet gave options) |
| fill gaps in a sentence | `fill`, `{{blank}}` for each gap |
| list several things / then circle some | `list` (`count`) / `pick` (`from` the list's id) |
| fill in a table | `table` |
| do something off-screen (use the class map) | `check` with `style: "task"` |
| spell words she hears | `spell` with `words: [{word, sentence}]` |
| find, pick or colour places | `map` (tap, or `legend` to colour) |
| read a map | `map` with `"mode": "show"` (`colorBy: "group"` for regions or continents, `highlight` to colour places in) |
| make a bar or line graph from data | `chart` with `"mode": "fill"` — the data goes in the `intro` or a `table`, never visible in the chart |
| read a graph | `chart` (`bar`, `line`, `pie`) |
| plot or read coordinates | `graph` (`x`, `y` ranges; `points`; `count`) |
| place or read fractions, decimals, whole numbers on a line | `numberline` (`min`, `max`, `step`, `ticks`, `fractions`) |
| draw or stamp on a picture, grid or compass | `draw` |
| just read a fact or tip | `note` |

Maps: `us-states`, `world`, `continents`, `counties-nc` ship with the app (region
ids and groups are in `docs/GUIDE_FORMAT.md`). For any other area — another
state's counties, towns, districts — make a map with the `guide-maps` skill and
carry it in the guide's `images`.

## Writing for the learner

- Sentences of 12 words or fewer, in her class's vocabulary. `**bold**` the one
  word that matters.
- One thing per part. If a worksheet question asks two things, make two parts.
- Write answers as text instead of `choice` unless the worksheet had choices:
  writing is the practice.
- Maps beat pictures of maps whenever she has to find something: she answers on
  the map and the grown-up sees what she picked. Keep `focus` tight (a region, or
  the states in question) so places are big enough to tap.
- A question that works from a map has the map on its page. Give it a `map` part
  with `"mode": "show"`, or say "the map" in its prompt or hint and put it after
  the map question: the app shows the nearest map before it (a `show` map first)
  with any question that mentions one, and keeps it in place while she moves
  between questions that share it. The same goes for a photo in `images`: questions
  in a row that list the same photo keep it on screen between them.
- Spelling: the list's order; a short, kind sentence per word using it the class's
  way; the word never appears anywhere she can see it (not in prompts, intros or
  notes).
- Keys a grown-up can check at a glance: map keys as names ("Washington, Oregon,
  California"), number keys with the working ("8 − 3 = 5").

## Validate and look at it

```sh
# JSON Schema (structure)
python3 -c "import json,jsonschema,sys; jsonschema.validate(json.load(open(sys.argv[1])), json.load(open('docs/guide.schema.json')))" guide.json
# The app's own check, and a picture of every part as she will see it
flutter test tool/guides/preview_test.dart --dart-define=GUIDE=guide.json        # → build/guide-previews/<id>.png
flutter test tool/guides/preview_test.dart --dart-define=GUIDE=guide.json --dart-define=DARK=true
```

Open the PNG and check: every prompt makes sense on its own, maps are framed on
the right places, charts that she fills in start empty, nothing gives away an
answer (spelling words, chart values, map keys).

## Deliver

- **Home server:** write `data/guides/<id>/guide.json` (plus `images/`). It shows
  up on the next refresh.
- **Accounts (lab/prod):** `PUT /api/guides/<id>` with the JSON and a grown-up's
  bearer token (`?for=<child id>` to give it to one child). Then upload pictures
  and carried maps: `POST /api/guides/<id>/images/<imageId>?name=<file>`.
- With "Approve guides before she sees them" on, it waits for a grown-up's
  **Approve & send**. Don't set `approvedAt` yourself.

## Checklist

- [ ] `schema`, `id` (= file/folder name), `title`, `subject`, `week`, `due`
- [ ] Standard sections, empty ones left out; questions numbered through
- [ ] Every part id unique; every answerable part has a `key`
- [ ] Most questions end with "I know because…"
- [ ] Maps/charts/graphs/number lines: `show` when they're to read
- [ ] Every question that talks about a map has one on its page (its own, or "the map" after a map question)
- [ ] Validated against the schema and by the preview test; preview looked at
