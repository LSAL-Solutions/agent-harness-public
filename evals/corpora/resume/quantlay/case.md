# Quantlay: case study

From sports data to decisions. Quantlay (quantlay.world) makes football forecasts. It is a sports research platform
connecting dense data, parlay tickets, live odds and conversational AI. Scope: models, the harness and mobile UX.

## The model

A joint 22-player model. Every game is simulated as 8,192 paths, and calibration enters once, at the end. The platform
is three DGX Spark nodes: 8,192 simulations a game, the models and the data lake. It runs on a k3s cluster applied from
Git by Flux.

## The product experience

- Research: the hero card shows who wins in 100, as one bar, with the calls. The weather scene sits over the game, live.
  Every line on the board comes next, then the matchup.
- Tickets: selected legs, current odds, and the research behind them.
- Ask AI: a question in context, the relevant research, and the answer in the view.

The live view of the featured game shows its weather scene, who wins as one number in 100 and one bar, the likely score
and total against the book's line, and tonight's strongest calls. The capture on this site is from 5 October 2026.

## The case

User need: make dense sports research useful on a phone, while connecting the information to tickets, live odds and
questions.

Engineering scope: model adaptation, a shared harness, a three-node DGX Spark platform, agent operations and an agent
marketing team.

Product experience: research first, inspect a parlay ticket, and ask a question with the relevant context still in view.

Design decision: position the product between numbers alone and chat alone, with useful context visible before the user
asks.

Proof to attach: the live product, a short walkthrough, a readable architecture view and dated model or workflow
evaluations.

## Built on the harness

Ask Quantlay, the Desk, runs on the harness's agents (quantlay_agent). The model reads the engine's resident tensors
through a read-only bus view, and works through typed, receipted tools. Every tool call passes a gate that allows
registered knobs only, and never a price, EV, edge, vig or odds. Every tool edge passes this law gate.

Inside Quantlay: Quantlay Ask (the Desk, the gate and the receipts) and the models (worlds counted on joint paths).
