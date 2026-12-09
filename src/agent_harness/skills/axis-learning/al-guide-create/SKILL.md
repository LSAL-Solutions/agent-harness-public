---
name: al-guide-create
description: Write an Axis Learning study guide (axis.study-guide/v1) from photos of a student's schoolwork and their research, laid out the way the app shows it, and check it with Axis's own rules before answering. Use for Axis Learning's guide call.
metadata:
  include_tools: check_guide
---

# Checking an Axis Learning study guide

Axis Learning is a study app for a household's K–12 students. A grown-up adds photos of schoolwork; the app copies
each photo out and researches what it is, and the guide call writes the guide. The call's request carries the app's own
instructions for writing it: the layout, the part table and the recipe for each kind of page. They are all you need, so
write the guide from them. This skill is for checking it, and for looking something up when the request leaves you
unsure. Your answer is the guide itself: Axis saves it through its own guide contract once it passes the call's rubric,
and it shows on the student's week (or waits for a grown-up's approval when the household approves guides first).

## Check it

Reading this skill gives you `check_guide`. Call it with the guide you have written: it returns `No problems.`, or each
problem as a sentence, by the same rules Axis applies to the guide it gets back and sends the model. Fix each problem
and check again until it says `No problems.`, then answer with the guide: one JSON object and nothing else.

## Look up only when you are unsure

Don't read these first.

- [references/GUIDE_FORMAT.md](references/GUIDE_FORMAT.md): the guide document, its sections, questions and every part
  type, as the app lays them out. [references/guide.schema.json](references/guide.schema.json) is its JSON Schema.
- [references/study-guide.md](references/study-guide.md): how a guide is written: layout, wording, keys and checks.
- [references/guide-maps.md](references/guide-maps.md) and [references/MAPS.md](references/MAPS.md): the built-in maps
  (`us-states`, `world`, `continents`, `counties-nc`) and how map parts find, colour and show places.
- Real guides, each with the research it came from:
  [corrected work](examples/w41-fix-adding-fractions.json) ([research](examples/research/graded-fractions-quiz.json)),
  [a newsletter week](examples/w42-water-cycle-week.json) ([research](examples/research/class-newsletter.json)),
  [a spelling list](examples/w41-spelling-unit-5.json) ([research](examples/research/spelling-list.json)),
  [a number line](examples/w41-fractions-on-a-number-line.json) and
  [a map](examples/w41-regions-of-the-united-states.json).
