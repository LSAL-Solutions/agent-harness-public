# Axis Learning: case study

The school week, made manageable. Axis Learning (axis-learning.app) makes weekly study guides. A guide arrives each
week; she answers it on any device and turns it in; a grown-up reviews it and the feedback comes back, live. Photos of
schoolwork become the week's material. Scope: weekly guides, a review loop, accounts, and web plus apps.

## How it works

A grown-up photographs schoolwork, and the household's own model, Nemotron 3 Nano Omni, writes the week's guide. She
answers on any device. A grown-up reviews it with Got it or Try again, hints, and a sticker, and the feedback comes back
live over NATS JetStream.

With accounts, households are kept apart in Postgres with row-level security, grown-ups sign in with Auth0, and her
devices pair with a code. It is one Flutter code base for the web site and the phone, tablet and Mac apps, on Material
3. A Dart server runs at home on JSON files, or with accounts.

## From photo to study plan

- Capture: a photo of schoolwork, a check of the details, and what goes into the week.
- Organize: the week shows what is left and what came back, the next step is in a tonal panel, and guides are planned for
  later weeks.
- Study: she answers and turns it in; Got it or Try again, with hints; and progress shows sessions, streak and
  try-agains fixed.

## Study styles

Three study styles: Explore for K–5, Build for 6–8 and Focus for 9–12. They are suggested by her grade and chosen by
her. How much guidance she wants is a separate choice.

## The case

User need: a child's weekly schoolwork turned into something she can actually work through, and a grown-up can review.

Product experience: open the week, answer the guide on any device, turn it in, and get the feedback back live: Got it,
Try again, a hint, a sticker.

Proof to attach: the live site, a guide from worksheet to turned-in round, the review loop and docs/ACCOUNTS.md.

## The demo and the harness

A public demo runs at axis-learning.app/demo. It is the real app, with every screen the family uses, on made-up content:
Ivy's week, held in the browser's memory. Nothing is kept, and the photo readings of the demo's three photos are
written in. The capture is from 6 October 2026.

Built on the harness: the repo ships the standards a harness follows to write guides and maps. Reading a photo of
schoolwork, the short lesson, the study helper, flashcards and the practice quiz run on example content and carry a
Sample tag until that backend lands.
