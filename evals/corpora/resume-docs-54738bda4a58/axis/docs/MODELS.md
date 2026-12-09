# Models: guides from photos, checking her answers, and the study helper

The server uses the household's own models on an OpenAI-compatible server (in the
cluster: vLLM serving **Nemotron 3 Nano Omni**, `http://[internal]/v1`)
for three jobs. All are optional: without a model server the app works as before,
grown-ups make guides by hand, and the study helper is off.

| Job | When | Code | Model call |
|---|---|---|---|
| **Write a guide from photos** | A grown-up adds photos (Grown-ups → **Add from photos**) | `backend/src/axis/models/writer.py`, prompts in `prompts.py` | Chat completions, three steps: the copy (all the photos in one request, thinking off), the research, then the guide (both think). The guide's prompt is the same for every guide, so the server's prefix cache holds it: the format's part table with a template and what she does for each part, then four finished guides |
| **Change a guide from a grown-up's feedback** | A grown-up opens a guide's menu (tap its row) → **Tell the writer what to change** | `backend/src/axis/models/writer.py` (`GuideWriter.revise`), `POST /api/guides/{id}/feedback` | Chat completions: one call (up to three while the app would refuse the guide), thinking on, the writer's own system prompt |
| **Check her answers**: complete, understood, in her own words | Before she turns a guide in (soft tips for her), when she does (for grown-ups), **Check again** | `backend/src/axis/models/checker.py` | Typed slots read from the model's logprobs, `POST /v1/chat/completions` |
| **The study helper**: hints, never the answer | She asks about a question while she works on it | `backend/src/axis/models/helper.py` (the guard: `answer_guard.py`; the chat's rules: `backend/src/axis/work/helper.py`) | Chat completions: temperature 0.2, 160 tokens out, thinking off, 45 s |

### Feedback on a guide

A grown-up reads a written guide and says what to change in words ("take out question 3, add two map questions, make
the last ones easier"; up to 2,000 characters). `POST /api/guides/{id}/feedback` with `{"feedback", "question"?,
"grade"?}` (a grown-up's sign-in, and the pass when one is on sale: 402 `pass_required`) waits for the writer and answers
`{"changes": [...], "guide": {...}}`: what it changed in a parent's words, and the guide as saved. The writer gets its
own system prompt (the same as writing, so the model server's prefix cache holds it) and a user turn with the guide as it
is and the feedback, then the pages the guide was written from; it answers `{"changes": [...], "guide": {...}}`. Those
pages are the copies the writer read (minus a page left out for being another subject), kept sealed with the guide
(`axis.guides.pages`, migration 4) when the writer finishes a draft, numbered as the writer saw them, so "the worksheet
says 3/4, not 4/3" can be checked against the page. The app never reads them (`Guide.pages` is server-side only). A
guide made by hand, or written before they were kept, has none: the model then takes the grown-up's word.

The revision is checked as any guide is (`guide_check.py`), and also: a part's id keeps its type (her answers are saved
by the part's id, so a part that becomes another type gets a new id) and something changed. A revision the app would
refuse is sent back with what is wrong, twice at most; the best attempt stands when it has no such problem. The guide
keeps its id, subject, week, due date, pictures, approval and answers; its `source` gets "; revised by <model> from a
grown-up's feedback". One revision at a time per guide (400 while the guide is being written or changed), and a draft
is not revised (400: write it from its photos first). 503 `revision_failed` says the writer couldn't, and the guide is as
it was. On an agent it is a plain turn (no call): the platform's guide rubric is for writing from photos.

### Through the agent harness's agent server

Each job can run on an agent of the agent harness instead of a model server: `<prefix>_URL` is the agent server
(`http://[internal]`), `<prefix>_AGENT` the agent and `<prefix>_KEY` Axis's platform key
(`HARNESS_GATEWAY_KEY`, the `axis-web-harness` Secret). A chat turn is then a run, `POST /runs/stream` with
`{"agent_id", "input": {"messages"}, "stream_mode": ["messages", "values"]}` (the same messages, pictures included),
followed as server-sent events, and its answer is the last message of the final `values` event (`error` says what
failed, and `end` ends it). **A run has no total wait**: a run that thinks for twenty minutes keeps sending the tokens
it thinks (the reasoning's too), so the only limit is silence: `timeout` (360 s) without a byte ends the call. Measured
on the lab server, 2026-10-14: 5,616 token events in a 100 s thinking turn, the longest silence half a second, and the
guide's run took 22-34 minutes with three at once. (A typed read, which takes seconds, is a `POST /runs/wait`.) The
agent sets its own sampling and system message.

Axis's key tells the harness the platform, so every run gets its Axis overlay (agent-harness
`platforms/axis-learning/AGENTS.md`). What kind of turn it is rides in the run's input as `call`:

| Turn | Run input | The harness adds |
|---|---|---|
| The study helper's chat, the research | `{"messages"}` | the Axis overlay |
| Copying the photos out | `{"messages", "call": "copy"}` | the overlay and the copy call's text (`copy.md`), the model's thinking off (`copy.model.json`): a thinking copy of six photos took over five minutes, and the upload waits for it |
| Writing the guide, and each fix it's sent back for | `{"messages", "call": "guide"}` | the overlay and the guide rubric (`guide.rubric.md`), the answer graded by Super |
| An answer check | `{"messages", "call": "check"}` | the overlay and the check's typed contract (`check.typed.json`), read from its model's typed head and never decoded |

The check's contract is the harness's (`platforms/axis-learning/check.typed.json`): the same three slots, cues,
choices and floors as the checker reads on a model server. Its reading comes back in the reply's
`response_metadata["typed_readout"]`: a cell per slot (`completeness`, `understanding`, `own_words`, with the answers
above), each `{state, value, margin, declared_mass, distribution}` as the harness's `read_cells` scores it. A
COMMITTED cell is sure; an UNSTABLE one is kept as a guess. The call is only a reading (agent-harness #115): when
every cell is sure the reply is the three answers as JSON, and otherwise it has no text, so a check costs the read
alone. A reply with no reading for every slot (the head couldn't be read) sends that answer to chat, a plain turn with
no call asking for the JSON; the next answer is read typed again.

A call the harness doesn't ship for Axis is refused with the ones it does. A new one (say the helper's own rules,
`helper.md`) is a file in the harness and the word here (`chat(..., call="helper")`). Lab: `general-omni` (Omni) writes guides from
photos and answers in the study helper, `general-lightning-1` (Lightning) checks answers. This replaces the old
gateway (`agent-service:2025`, `/chat/completions` and `/harness/typed`), which the harness's redesign removed.

**The household, both ways.** Each run names the household it is for as its visitor (`X-Visitor-Id`), so it acts for
`axis-learning/<household>`. Axis's own agents (`axis-omni`, `axis-lightning`: agent-harness's `axis-learning` team)
read that household's guides at `/axis/`, and the harness reads them from Axis itself: `axis.api.harness`, on a port of
its own (`AXIS_HARNESS_PORT`, 8081) that no tunnel reaches, opened only by the harness's key (Axis keeps its SHA-256,
`AXIS_HARNESS_KEY_SHA256`), one household a request (`X-Axis-Household`). Axis unseals; the harness never holds
Axis's keys. Read-only. Photos are never read back: a page's photo goes to the agent in the run's own message.

| Request | Answer |
|---|---|
| `GET /harness/guides` | `{"guides": [{"id", "title", "subject", "week", "due", "status", "updated"}]}` |
| `GET /harness/guides/<id>` | the guide's document, as a grown-up's app has it (a draft included) |

## Writing a guide from photos

Adding photos is the main way a guide is made. The app saves a **draft**: an
ordinary guide document with `"draft": {"status": "new", "photos": ["photo-1", …], "notes": "…"}`,
no sections, and a photo slot per page. It uploads the photos to their slots, then
calls `POST /api/guides/<id>/write` (body `{"grade": "4"}`). The draft shows on the
grown-ups' planner, never to her (the server leaves drafts out of a child's state;
the app's `visibleGuides` does too).

**Pages come from a scan, a photo or a PDF.** *Add from photos* offers **Scan pages** (the phone's document scanner:
straightened and cropped), **Take a photo**, **Choose photos** and **Choose a PDF** (a worksheet that came as a file).
A PDF is sent to `POST /api/documents/pages` (`{"name", "data": base64, "max": the room the guide has left}`), and the
server draws its first `max` pages as JPEGs (PDFium at 150 DPI, never past 3,000 pixels a side, `axis.documents`; at
most 25 MB in; no model, nothing stored) and answers `{"total": pages in the PDF, "pages": [{"name", "data"}]}`. The app
adds them like picked photos, so from there a PDF is photos: the same six-page limit, copy and guide. A PDF with more
pages than room says how many were left out. The page counts and sizes are the limits that let a stranger's file be
drawn in the server's own process.

The writer, in the background:

1. **Copies the photos out** as text, with her answers `(student: …)` and the
   teacher's marks `[marked wrong]`, `[score: 6/8]`: **all of a guide's photos in
   one model call, as they upload**. The app sends them in one request
   (`POST /api/guides/<id>/photos`, base64), and one step saves them and sends the
   same bytes to the model, at the same time (`axis.pictures`). Each page's copy is
   kept with the draft, so writing starts from the copies and nothing reads a photo
   back. The photos go as Deep Agents' image blocks (`{"type": "image", "base64",
   "mime_type"}`; the harness puts them into Omni's chat template, and a model server
   gets `image_url`), each named "Photo N:", and each answer starts
   `=== Photo N ===`: told "page 3 of 4", Omni copied out its own instructions, so
   a photo is named, never paged. The request is NVIDIA's shape for Omni (its model
   card's examples): **one user turn, the instructions first, then the photos, and no
   system turn**. Measured on real pages (2026-10-13), instructions in a system turn
   were echoed back as the answer 14-42% of the time, 35-84% when the ask came before
   the photos, and 0% in the user turn. The copy does not think, and the model's
   card sampling applies (see below). Copies that are not the page are asked once
   more, together, then the guide fails naming the photo to take again: no word of
   the page (nothing but `[?]`), the instructions written back, Omni's layout tokens
   (`<x0.40><y0.11><class_Caption>`), or a blank or phrase written over and over. A
   short copy is a page: a four-word spelling list is read. Omni takes six images a prompt (its
   vLLM `--limit-mm-per-prompt`, and the harness's omni arm), a guide's most. A
   copy that fails as they upload leaves the photos saved; they are copied when the
   guide is written, in one call too.
2. **Researches first** (thinking on): what the pages are — graded work, a spelling list, a class
   newsletter, a worksheet, a test review, notes — and what that kind needs: the
   missed questions and right answers, the spelling words with a sentence each, the
   week's topics and test dates (JSON).
3. **Writes the guide** (thinking on) to that kind's recipe and the study-guide rules (JSON mode). A correction guide redoes only the missed questions; a
   spelling list becomes a `spell` part; a newsletter becomes practice on its topics
   with a spelling section.
4. **Checks it** (`guide_check.py`, the same rules as the app's `StudyGuide.validate`
   plus the type slips a model makes) and sends problems back to the model, twice
   at most.
5. Replaces the draft with the guide: id, week, due date (or the test date the
   research found, when the grown-up chose "From the photos"), subject, author and
   the photos are kept; `source` says what it was written from. It then follows the
   household's "approve guides first" setting like any other guide.

**Thinking and sampling are the model card's** (owner's rule: never greedy). Omni's thinking mode is
temperature 0.6, top_p 0.95 (vLLM applies them to a request that sends none) with a reasoning budget of 16,384
and 1,024 grace; the research and the guide step think, on that budget, and the thought's budget is added to
`max_tokens` so a long thought never takes the answer's room (on a model server a turn that thinks waits up to 15 minutes; on the agent server a run is
followed and has no total wait, above). The copy does not think. Only a yes/no gate pins its sampling (the checker's chat fallback, temperature 0). Greedy
decoding (`temperature 0` or `top_k 1`, which the card also gives for non-thinking) looped on every worksheet
photo tried: a blank written as `Name: ____` went on to the token limit. On the agent server the arm sets both
(Omni: thinking on, the card's sampling).

Every step may write what Omni's card allows (20,480 tokens: its generation config would stop an unasked reply at
16,384), with no cap of Axis's own (owner, 2026-10-11). The caps there were cut guides short: at 8 pages the research
ran out of its 4,000 tokens mid-JSON, and the write needed 12,816 of its 12,000.

**At most 6 photos a guide** (`axis.guides.MAX_PHOTOS`, sent to the app in `/api/config` as `maxPhotos`): one
assignment or packet. Measured on Omni with these pages (2026-10-12): 4 pages wrote in 3 minutes, 6 in under 2; at 8
the write took 223 s and still had problems to fix, and each fix is the whole guide again, so 8 pages with its fixes
nears the planner's 15 minutes before it calls a draft stuck. The app's picker stops at the photos that still fit and
leaves out (and says so) any more picked at once; the server refuses a draft with more.

On failure the draft says why (`status: failed`, `error`) and the planner offers
**Try again** or **Make it by hand** (the builder, with the photos kept). Events:
`guide.updated` with `data.draft` = `writing`, `written` or `failed`.

The same steps, for Claude or another harness: `.claude/skills/guide-from-photos`.
Change the skill and `prompts.py` together.

**Spelling needs no speech model.** The app reads each word and its sentence aloud
with the device's own voice (`flutter_tts`: iOS/macOS AVSpeechSynthesizer, Android
TextToSpeech, the browser's speech synthesis). Omni reads images and writes text;
in the cluster it's deployed with images only (`--limit-mm-per-prompt` image 2,
audio 0, video 0). It reads the list and writes a sentence for each word.

## Checking her answers: complete, understood, in her own words

Each **written answer** (a `text` part) is read three ways:

| Reading | Answers | What it means |
|---|---|---|
| Completeness | complete · partial · missing | Does it respond to everything the question asks for? |
| Understanding | yes · partly · no | Is it right (against the answer key) and, where the question asks why or how, explained so she clearly gets it, for her grade? |
| Own words | yes · no | Does it read like a student of her grade wrote it, or like text copied from a website or written by an AI? |

Looking things up is fine; what matters is that she understands it. So "may not be
in her own words" is a nudge for a grown-up to ask her to explain it, never a
verdict, and it combines three signals:

- **Pasted.** The app counts characters that arrive in an answer box at once
  (25 or more: a paste, not typing or autocomplete) and saves them with her
  sheet (`pasted`, per part; cleared when she clears the answer). Flagged when
  most of the answer was pasted.
- **Reading level.** The Flesch–Kincaid grade of answers of 15 words or more,
  against her grade (the household's, or the one her app sends): flagged at four
  grades or more above hers.
- **The model**, when its own-words reading is sure.

### When, and for whom

- **Before she turns it in** (soft feedback, for her): **Turn it in** first runs a
  soft check (`POST /api/answers/<id>/check` with her answers, pastes and grade;
  rated, returned, never stored or shown to grown-ups), and **Check my answers**
  runs it on its own. She gets a few kind tips, one per answer at most, only where
  the model is sure, and never the answer: "Good start! Does it answer every part
  of the question?", "Can you add why? A reason or an example helps.", "Take another
  look. Check the Learn it notes, then try again.", "Try writing it in your own
  words, like you're telling a friend." She can go to the question, keep working,
  or turn it in anyway.
- **When she turns it in** (for grown-ups): the same readings, stored, and shown
  in the review next to each answer: "Partly there · Partly understands", "May not
  be in her own words: pasted 140 characters · reads like grade 11. Ask her to
  explain it.", with a summary, **Send back the ones that need more** (not complete,
  or not yet understood) and **Check again** (`POST /api/checks/<id>`).

### How the model reads it

One conversation per answer: the instructions (the same every time, so the model
server's prefix cache keeps them), her grade, the question, the part, the answer
key, her other answers to the question (an "I know because…" explains them) and
her answer. It is read as three **typed slots**, the way the agent harness's
`LogprobHead` reads them: one request per slot, side by side, each asking the
slot's cue as a user turn and taking a single reply token with its top 20
log-probabilities:

```json
POST <AXIS_LLM_URL>/chat/completions
{"model": "nemotron-3-nano-omni", "messages": [..., {"role": "user",
  "content": "Completeness (complete, partial or missing):"}],
 "max_tokens": 1, "temperature": 0, "logprobs": true, "top_logprobs": 20,
 "chat_template_kwargs": {"enable_thinking": false}}
```

| Slot | Cue | Answers |
|---|---|---|
| `completeness` | Completeness (complete, partial or missing): | complete, partial, missing |
| `understanding` | Shows she understands (yes, partly or no): | yes, partly, no |
| `own_words` | In her own words for her grade (yes or no): | yes, no |

vLLM's logprobs are the raw model's log-softmax, so each is a log-probability over
the whole vocabulary. For each answer, the tokens that spell it in any case or
spacing (`yes`, ` Yes`) add up; an answer the server didn't list gets the least
listed log-probability, so the margin over it is a lower bound. The checker then
scores each slot like the harness's `read_cells`: the top answer, its probability
among the declared ones, the **margin** over the next (in logits) and the
**declared mass** (how much of the vocabulary's probability the declared answers
hold). A reading is **sure** when margin ≥ 2.5 and mass ≥ 0.013 (the harness's
default gates); an unsure one shows "not sure, have a look" to grown-ups and gives
her no tip.

- The three slots share the conversation, so the server's prefix cache computes it
  once. The checker checks one guide at a time (soft checks queue with the rest).
- A blank answer is missing without asking the model. Everything else she answers
  (choices, blanks, lists, tables, maps, charts, spelling) is counted by the app
  from what she filled in (`completenessOf` in `lib/model/work.dart`).
- A server that sends no logprobs, or refuses 20 (vLLM's `--max-logprobs`), is
  asked in ordinary chat for the same three readings as JSON (`via: "chat"`), from
  then on, unless `AXIS_CHECK=typed`.

Turn-in ratings are a document of their own for grown-ups only (`axis.checks` in Postgres, sealed, readable only by
grown-ups, written only by the server):

```json
{"guideId": "w41-fix", "round": 2, "status": "done", "by": "nemotron-3-nano-omni", "via": "typed",
 "ratings": {"q1.a": {"rating": "partial", "sure": true, "p": 0.91, "margin": 3.1,
                      "understanding": "partly", "understandingSure": true,
                      "ownWords": "no", "ownWordsSure": true,
                      "words": "check", "why": ["pasted", "level", "model"], "pasted": 140, "level": 11.2},
             "q1.because": {"rating": "missing", "rule": true}}}
```

When the model is trained on K–12 work, point `AXIS_LLM_URL` (or `AXIS_CHECK_URL`)
at the server serving it, and `AXIS_CHECK_MODEL` at its model. Events:
`check.updated` (turn-in checks only).

## The study helper: a chat kept with each round

She asks the helper about one question; it guides her and **never gives the answer**. Its chat is kept with the
round she is working on (per question), and grown-ups see it in the review with how many hints she had. Soft tips
(above) stay unstored; the helper's chat is kept.

`POST /api/helper/<guide>` from her device (only a child's device; 12 a minute):

```json
{"question": "q2", "ask": "stuck", "guidance": "stepByStep"}
{"question": "q2", "ask": "word", "text": "denominator", "guidance": "aLittle"}
{"question": "q2", "ask": "text", "text": "I added them and got 12", "guidance": "independent"}
```

| `ask` | Her turn reads | Uses a hint |
|---|---|---|
| `stuck` | I'm stuck | yes |
| `tell` | Just tell me | yes: a smaller next step, never the answer |
| `word` | What does `<text>` mean? (or `text` as sent when it ends in `?`) | no |
| `check` | Check my thinking: the server reads her current answers to that question from her sheet | no: it reflects, never says right or wrong |
| `text` | what she typed or said (up to 500 characters) | when it asks for help ("help", "hint", "I don't get it", "how do I…", "the answer"…), or, independent, when it answers "What have you tried so far?" |

The answer is the whole chat for that question and round, `200 {"chat": …}`:

```json
{"chat": {"guideId": "w41-fractions", "round": 1, "questionId": "q2", "guidance": "stepByStep",
  "turns": [{"by": "helper", "text": "Hi Axis! I'll help you think. I won't give the answer.", "at": "2026-10-12T15:00:00.000Z"},
            {"by": "student", "text": "I'm stuck", "ask": "stuck", "at": "2026-10-12T15:01:00.000Z"},
            {"by": "helper", "text": "Count on from **three**.", "hint": 1, "at": "2026-10-12T15:01:02.000Z"}],  // a turn may add "visual": {"id": "helper-visual", "type": "chart", "mode": "show", …}
  "hints": 1, "maxHints": 3, "handedOff": false, "reported": false}}
```

**Hints follow her guidance**, per question per round: step by step, up to 3; a little guidance, 2; independent, 1,
after she has said what she tried. When they're used up, a step gets "That's all my hints for this one. Give it your
best try. Your grown-up will help after." with no model call. The chat opens (no model call) with "Hi <name>! I'll
help you think. I won't give the answer." (step by step), "I can help you think it through. I won't give the answer."
(a little guidance) or "What have you tried so far?" (independent); independent asks for a hint before she has said
what she tried get "What have you tried so far? Tell me, then I'll give you a hint.". The app may show the opener
before her first ask: the server writes the same words when the chat starts.

**Which round.** A chat belongs to the round her next turn-in will be: round 1 before her first turn-in; n + 1 while
her sheet is a draft of round n (taken back, or fixing up after feedback on round n). While her sheet is turned in she
can't ask (400) until feedback comes back and she starts fixing, which begins the next round's chats. `GET
/api/state` gains `"helper": {"<guideId>": [chat, …]}`: hers are the round she is on (the one she's working on, or the
one she turned in); grown-ups get every round's.

**It teaches in small steps, stays on the question and short.** The model reads the instructions (`HELPER_INSTRUCTIONS` in
`prompts.py`, the same every time for the prefix cache: how it helps, *how it teaches* (find where she is, start from
what she has, one small step in order, one question or one place to look, explain a word then hand the question back,
a smaller or different step when a hint did not help) and how it writes), her first name and grade, her guidance and hints so far, the question (title,
intro, each part's prompt, hint, options, what's on the page), each part's answer key, marked "only for you; never say
it", her answers, and the chat, her turn last with what this reply should do. Every reply is vetted before she sees it:

- **Never the answer** (`AnswerGuard`): after normalizing case, punctuation, bold and numbers, a reply may not contain a
  key or an item of a listed key as whole words (a spelling part's words are its key), a number from a key (standing
  alone; 2 to 20 as words too), or a choice's right option named without the others, or its letter ("the answer is
  b", "option b", "(b)"). Short everyday keys ("yes", "no") count only said as the answer. What's already on her page
  (the question's own words, not its number) may be said. A reply that leaks is replaced by the next generic step
  ("Read the question again. What is it asking you to find?", "Look at the **notes** for this question. What do they
  say?", "Try one small step. Then check it with the question.", or the ask's own generic reply); it still counts as
  that hint.
- **Readable**: plain words as long as the explaining needs, in short paragraphs, **bold** where it matters; headings,
  links, images and emoji are taken out. A reply that is empty or runs past 200 words is sent back once ("too long for
  a chat"), then replaced by the generic step. (There is no sentence cap: a new idea can take a few sentences, an
  example or a picture; the prompt asks for under about 120 words.)
- **A picture** (owner 2026-10-21: "create graphs, charts as needed for explanation"): a reply may end with one
  fenced block, ` ```visual `, holding one guide part (docs/GUIDE_FORMAT.md) the student only looks at: a `chart`
  (bar, line, pie; 2 to 12 items), `numberline`, `graph` or `map` (`us-states`, `world`, `continents`, `counties-nc`).
  The app draws it with the code that draws a guide's own. The block is never trusted as written:
  `axis.models.visual.parse_visual` keeps only the fields each kind has, bounds their sizes and forces `mode: "show"`; one that is not JSON, not one of those kinds or out of bounds is dropped and the words go
  alone. The answer guard reads the picture's words and numbers as it reads the reply's, so a bar, a mark or a
  highlight that shows the answer is dropped too (the words stay if they are clean). The turn keeps it as
  `"visual": {...}` beside `"text"`.

**It hands off.** If she seems upset or says something that isn't schoolwork and matters, the reply is "Let's tell
your grown-up." (clear words, like "I'm scared" or "being bullied", without asking the model; the model hands off the
rest by saying it). The chat is flagged (`handedOff: true`, no hint used) and, the first time, `helper.flagged` goes to
the grown-ups only (`grownups:<household>`, never her channel): `{"type": "helper.flagged", "child", "guideId", "by",
"data": {"round": 1, "questionId": "q2"}, …}`.

**She can report a reply** (App Review 4.7.1): `POST /api/helper/<guide>/report` with `{"question": "q2", "turn": 2}`
(the turn's place in the chat as kept, counted from 0; only the helper's replies, never its hello; 30 a minute) marks
the turn `"reported": true` (the chat's `reported` too) and, the first time, sends `helper.flagged` to the grown-ups only
with `"data": {"round": 1, "questionId": "q2", "reported": true, "turn": 2}`. The chat comes back. A reply the helper was
already writing still lands, and the report stays on the turn.

**Asking is good**: grown-ups see it as help asked (her turns are counted in learning stats, `GET /api/stats`), never
as a miss.

**When the model fails** or is slow (45 s), the ask fails with `503 {"error": "the helper isn't reachable right now",
"code": "helper_unreachable"}` and nothing is kept: her turn isn't stored, so she can ask again. Other answers: 403
for a grown-up's sign-in, 404 for a guide or question she can't see (or no helper on the server), 400 for a bad body
or a turned-in round, 429 past 12 asks a minute.

## Settings

| Variable | Example | |
|---|---|---|
| `AXIS_LLM_URL` | `http://[internal]/v1` | the model server; turns both jobs on |
| `AXIS_LLM_MODEL` | `nemotron-3-nano-omni` | the served model (must read photos) |
| `AXIS_LLM_KEY` | from a Secret | a bearer key, if the server wants one |
| `AXIS_LLM_THINKING` | `true` | the default for a step that doesn't say; the writer's steps do (research and guide think, the copy doesn't) |
| `AXIS_LLM_JSON_OBJECT` | `false` | `true` (the default) asks for JSON with `response_format: json_object`, which vLLM takes; `false` leaves it out and the prompt alone asks for one JSON object, for a server that refuses it. Anthropic's OpenAI-compatible endpoint (`https://api.anthropic.com/v1`) takes only `json_schema` (measured 2026-10-19: `400 response_format.type: Input should be 'json_schema'`) and ignores the vLLM-only thinking fields, so Claude runs with this `false`. The checker's and helper's settings inherit it |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | `true`, from a Secret, `axis_prod` | **the alpha only:** traces each model call the server makes straight to a model server (the direct route, which has no agent server to trace it) to LangSmith: the step (copy, research, guide, check, helper), the messages (a picture is a line about its size, never the image), the answer, the model's reasoning, the tokens. Off unless the first two are set. **A trace holds a child's schoolwork: turn it off (delete `LANGSMITH_TRACING`) before a family is in the household.** `axis.models.tracing` |
| `AXIS_WRITER_URL`, `AXIS_WRITER_MODEL`, `AXIS_WRITER_KEY`, `AXIS_WRITER_THINKING`, `AXIS_WRITER_JSON_OBJECT` | `https://api.anthropic.com/v1`, `claude-haiku-5-5`, from a Secret, , `false` | the guide writer's own model (default: `AXIS_LLM_*`). Only the writer gets the key: the checker and the helper inherit `AXIS_LLM_*`, never this, so a hosted model's key is never sent to the cluster's servers, and only the guides' photos' copies and pages go to it |
| `AXIS_CHECK` | `auto` | `auto` (typed slots from logprobs, else chat), `typed` (never chat), `chat` or `off` |
| `AXIS_CHECK_URL` | | another server for the checker (default: `AXIS_LLM_URL`) |
| `AXIS_CHECK_KEY` | from a Secret | the checker's bearer key (default: `AXIS_LLM_KEY`) |
| `AXIS_CHECK_MODEL` | | the checker's model (default: `AXIS_LLM_MODEL`) |
| `AXIS_HELPER` | `on` | `on` (the default, when there is a model server) or `off` |
| `AXIS_HELPER_URL`, `AXIS_HELPER_KEY`, `AXIS_HELPER_MODEL` | `https://api.anthropic.com/v1`, from a Secret, `claude-haiku-5-5` | the helper's own server, key and model (default: `AXIS_LLM_*`); it never thinks first. Prod's helper is on Claude (owner 2026-10-21) while a trained Lightning is made: moving it there is these two or three settings, `AXIS_HELPER_URL` at Lightning's server and `AXIS_HELPER_MODEL` at the adapter's served name, with the same instructions, vetting and hand-off. The writer's key is not the helper's: each takes its own. |

Every chat request says `"stream": false` (one JSON answer). A server that doesn't send `logprobs`
back is asked in chat (`auto`).

`GET /api/config` says `"writer": true`, `"checker": true` and `"helper": true` when they're on;
the app shows **Write the guide**, **Check again** and the study helper only then. On the cluster the
pod also needs network policy egress to the `llm` namespace (`vllm-omni`, TCP 8600).
