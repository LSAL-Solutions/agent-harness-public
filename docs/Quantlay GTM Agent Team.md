# Quantlay GTM Agent Team

A deep-agent system for short-form video marketing on TikTok, Instagram and YouTube Shorts. Built on `deepagents` over LangGraph, orchestrated by Sonnet 5.5, with Gemini and local models doing the volume work.

---

## The strategic premise

Most brands struggle for content. **You have an infinite, automatically-generated supply of it.** Every game × every condition × every market is a publishable fact, and each one is a fifteen-second video: a question, a number moving, a count. The content engine is the product.

That changes what the agent team is for. It is not a creative department inventing campaigns — it is a **mining and packaging operation**: find the surprising cell in the matrix, package it, ship it, learn which kind of surprise travels.

Two constraints shape every decision below:

- **The no-picks posture.** Content may state what the model counted. It may never say what to bet. This is both a positioning asset and a legal shield, and it has to be enforced mechanically rather than by prompt instruction.
- **Platform mechanics are the bottleneck, not generation.** You can produce a thousand clips a day. TikTok will accept roughly 25.

---

## Architecture

### Why deep agents rather than a plain LangGraph workflow

The `deepagents` harness gives you four things this workload specifically needs:

| Capability | Why it matters here |
| --- | --- |
| **Planning (`write_todos`)** | A week's campaign is a multi-step plan that changes as games resolve. The agent adapts its own todo list rather than running a fixed DAG. |
| **Filesystem backend** | Video files, transcripts, render manifests and analytics dumps are large. Offloading them to disk instead of context is the difference between working and OOM. |
| **Subagents with isolated context** | The scriptwriter should never see analytics JSON; the publisher should never see brand strategy. Isolation keeps each agent cheap and on-task. |
| **Human-in-the-loop interrupts** | Nothing publishes to a live account without approval. LangGraph's interrupt is the gate. |

`deepagents` defaults to a Claude Sonnet model and is model-agnostic for any tool-calling LLM, so mixed routing is native rather than bolted on.

### Graph shape

```
                    ┌─────────────────────────────┐
                    │  CAMPAIGN DIRECTOR (Sonnet) │
                    │  write_todos · plans week   │
                    └──────────────┬──────────────┘
                                   │ task()
        ┌──────────────┬───────────┼───────────┬──────────────┐
        ▼              ▼           ▼           ▼              ▼
    ┌────────┐   ┌──────────┐ ┌─────────┐ ┌────────┐   ┌──────────┐
    │ SCOUT  │   │  ANGLE   │ │ SCRIPT  │ │ VISUAL │   │  AUDIO   │
    │ trends │   │  MINER   │ │ WRITER  │ │ PROD.  │   │  PROD.   │
    └────┬───┘   └─────┬────┘ └────┬────┘ └───┬────┘   └────┬─────┘
         └─────────────┴───────────┴──────────┴─────────────┘
                                   │  writes to /renders
                                   ▼
                    ┌─────────────────────────────┐
                    │   ASSEMBLER (deterministic) │  ← not an LLM
                    │   Remotion / ffmpeg         │
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │   CLAIMS GATE (Sonnet)      │  ← hard fail-closed
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │   HUMAN APPROVAL (interrupt)│
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │   PUBLISHER (Haiku/local)   │
                    └──────────────┬──────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │   ANALYST (Gemini) → Store  │ ──┐
                    └─────────────────────────────┘   │
                                   ▲                  │
                                   └──────────────────┘
                                     feedback to Director
```

The loop closes through LangGraph's `Store`, so what worked last week conditions next week's plan across threads.

---

## The team

### 1 · Campaign Director

**Persona.** A publication's managing editor. Decides what the week is about, who covers what, and what gets killed. Never writes copy.

**Model:** Sonnet 5.5 — the only agent that needs full reasoning over the whole state.

**Tasks**

- Builds the week's content plan from the slate (16 games) and last week's performance
- Allocates volume across platforms within the posting caps
- Spawns and supervises subagents; re-plans when a game moves or an injury lands
- Owns the editorial ratio (see *Content mix* below)

**Tools:** `write_todos`, `task`, filesystem, Quantlay slate API (read-only), `Store` read/write

---

### 2 · Scout

**Persona.** Someone who lives on the timeline. Knows what sound is peaking and what the discourse is about this week, and has no opinion about football.

**Model:** Local (Qwen/Llama class) for classification and dedupe; Gemini for multimodal trend video understanding.

**Tasks**

- Watches trending audio, formats, and hooks on each platform
- Monitors the football conversation for the questions people are actually arguing about
- Flags a trend as *usable* or *not usable* against the brand constraints
- Produces a ranked brief, never a script

**Tools:** TikTok Research API (if approved) or a third-party trends feed, platform search, RSS/X listening, vector store for dedupe against what you already posted

**Honest note:** trend-chasing is where brand safety usually fails. Scout proposes; Director disposes.

---

### 3 · Angle Miner ★

**The one that matters. This agent has no equivalent at any competitor.**

**Persona.** A data journalist with a standing brief: find me the number that makes someone say "wait, what?"

**Model:** Local model for the sweep (thousands of cells, cheap), Sonnet 5.5 for selecting and framing the finalists.

**Tasks**

- Sweeps the conditional matrix for the week: every market × every condition × every rung of the scope ladder
- Ranks cells by **surprise** (distance from the unconditioned baseline) subject to a **hard sample floor**
- Rejects any cell below the density threshold — no exceptions, no rung-shopping
- Returns \~20 candidate facts per week with their provenance: run id, rung, sample count, delta

**Tools:** Direct query access to the saved population, the scope-ladder resolver, the density gate, `Store` for what has already been published

**The risk to engineer against:** with \~40 markets both ways across four rungs, you have thousands of cells per game. Hunting for the biggest delta will reliably find noise. The sample floor must be fixed in configuration, stated in the output, and not adjustable by the agent.

---

### 4 · Scriptwriter

**Persona.** Writes like a knowledgeable friend texting you, not like a brand. Fifteen seconds, one idea, no preamble.

**Model:** Sonnet 5.5 — voice is the thing worth paying for.

**Tasks**

- Turns one mined fact into a hook, a reveal and a close
- Produces three hook variants per fact for A/B
- Writes the caption, the on-screen text, and the alt text
- Never invents a number; every figure is passed through from the Angle Miner's payload

**Tools:** Brand voice file (filesystem), hook pattern library, the fact payload, `Store` of past performance by hook type

**Guardrail:** the script template has typed slots for figures. The model fills prose around them; it cannot author a digit.

---

### 5 · Visual Producer

**Persona.** A motion designer who only ever uses the house kit.

**Model:** Sonnet 5.5 for composition decisions; Gemini/Veo for b-roll only where a generated clip is genuinely needed.

**Tasks**

- Builds the render manifest: which product state to capture, which condition chips to animate, which number moves
- **Primary visual is always the real product**, captured headlessly from the live build — the number moving is the content
- Generated or stock footage is the exception, never the subject
- Produces platform crops: 9:16 for all three, with safe areas per platform

**Tools:** Headless browser capture against the real app, the design token file, Remotion component library, Gemini image/video API, asset store

**Why product-capture beats generated video here:** your visual is a count changing in response to a condition. No generative model can produce that truthfully, and a fabricated number in a marketing clip would be the single most damaging thing this system could ship.

---

### 6 · Audio Producer

**Persona.** Picks the sound, cuts to the beat, knows what's licensable.

**Model:** Local for TTS and alignment; small model for selection.

**Tasks**

- Voiceover generation and timing alignment to the render manifest
- Trending-sound selection from the platform's commercial library only
- Caption timing (burned-in captions, since most views are muted)

**Tools:** TTS API, forced-alignment library, platform commercial music catalogue, loudness normalisation

**Licensing note:** trending sounds on TikTok's general library are generally not cleared for business accounts. Use the Commercial Music Library or original audio. This is a common and expensive mistake.

---

### 7 · Assembler

**Not an agent. A deterministic pipeline step, and it should stay that way.**

Takes the manifest, renders the video, produces per-platform variants with correct durations and encodings. Remotion or ffmpeg. An LLM in this position adds latency, nondeterminism and cost for no benefit.

Cross-platform encoding is a real trap: a 180-second Shorts-legal video will fail against Instagram's limits, TikTok wants chunked upload sessions while Meta wants a synchronous two-step container initialisation. Encode per platform, validate before queueing.

---

### 8 · Claims Gate ★

**Persona.** A compliance reviewer who has never once been talked around.

**Model:** Sonnet 5.5. Do not economise here.

**Tasks** — fail-closed on any of:

- A figure in the script that does not match the Angle Miner payload exactly
- Any word from the forbidden list: *lock, guaranteed, edge, value, should, will, expect, bet, pick, free money*
- Any implied recommendation, including by juxtaposition with odds
- A cell below the sample floor that slipped through
- Missing provenance (run id, rung, sample count)
- Any claim about accuracy or track record not sourced from the calibration record

**Tools:** The fact payload, the forbidden-term list, a figure extractor, the calibration record

**Design rule:** this is the same contract as *The Read* on the product side — every figure must bind to source, and a failure produces no output rather than a softened one. Reuse the implementation.

---

### 9 · Publisher

**Persona.** A release engineer. Cares about tokens, queues and retry logic. Has no opinions about content.

**Model:** Haiku or local — this is mechanical work.

**Tasks**

- Holds the publishing queue against each platform's real limits
- Handles the two-phase upload flows and polls for processing completion
- Manages token refresh, backoff, and duplicate detection
- Schedules into tested time windows per platform

**The limits you are actually designing against:**

| Platform | Hard constraints |
| --- | --- |
| **TikTok** | Content Posting API: 6 upload-initiation requests/min per user token; \~15–25 posts per account per day depending on tier, **shared across every API client posting for that account**. Access tokens expire every 24h. Unaudited apps force private visibility — you cannot ship public content from sandbox. Audit is roughly 1–2 weeks on a clean first pass. Poll `publish_id` rather than assuming availability; `spam_risk_too_many_posts` means slow down or de-duplicate. |
| **Instagram** | Business or Creator account plus Meta Developer App plus App Review, measured in weeks. Two-step publish: create container, then publish, with video processing in between. 50 API-published posts per 24h rolling window per account (some sources cite 100 — verify against your app's actual quota, which scales with performance). All single feed videos publish as Reels. Stories are business-account only. |
| **YouTube Shorts** | Accepts up to 180s, which Instagram will reject — never reuse the same encode. |

**Build-or-buy:** a unified publishing API wraps all three behind one endpoint and ships an MCP server exposing publishing, scheduling and analytics as agent-callable actions with pre-publish validation for duplicate content, banned hashtags and posting limits. Given that the platform mechanics are the least differentiated part of your stack, **buy this**. Spend your engineering on the Angle Miner.

---

### 10 · Analyst

**Persona.** Reads the numbers, says what changed, proposes one experiment.

**Model:** Gemini — long context and cheap over large analytics dumps.

**Tasks**

- Pulls per-post performance into the filesystem, writes a weekly digest
- Attributes performance to features: hook type, fact category, surprise magnitude, scope rung, time of day
- Writes findings to `Store` so the Director's next plan is conditioned on them
- Flags the fact categories that consistently travel — this eventually becomes the Angle Miner's ranking prior

**Tools:** Platform insights endpoints, site analytics, filesystem, `Store`

---

### 11 · Community (human-supervised)

**Persona.** Replies like a person. Never argues, never predicts.

**Model:** Sonnet 5.5 drafting, human sending — at least for the first season.

**Why not autonomous:** the comment section on a football analytics post is wall-to-wall requests for picks. An autonomous replier will eventually give one, and that single reply is a regulatory and positioning problem in a way a bad video is not. Draft-and-approve until you have months of logs.

---

## Model routing

| Role | Model | Why |
| --- | --- | --- |
| Director, Scriptwriter, Claims Gate, Angle framing | **Sonnet 5.5** | Judgement, voice, and the one gate that must not be fooled |
| Analytics digestion, trend video understanding, b-roll | **Gemini** | Long context over dumps; native video generation and understanding |
| Matrix sweep, dedupe, classification, embeddings, TTS | **Local** | Thousands of cheap calls per week; no reason to pay per token |
| Publisher mechanics | **Haiku or local** | Deterministic API work |

Route by *consequence of failure*, not by task difficulty. Anything whose failure ships a false number to the public gets Sonnet.

---

## Content mix

Volume is capped by platform, so the scarce resource is slots, not ideas. A defensible weekly ratio:

| Share | Type | Source |
| --- | --- | --- |
| 50% | **The surprising cell** — one condition, one number moving | Angle Miner |
| 20% | **The week ahead** — five things worth watching | Angle Miner, editorialised |
| 15% | **Settled** — what happened against what we said, including misses | Settlement data |
| 10% | **How it works** — the builder, in fifteen seconds | Product capture |
| 5% | **Reactive** — a trend the Scout caught that genuinely fits | Scout |

**Post the misses.** In a category where every competitor posts only their wins, publishing a settled forecast that was wrong is the cheapest credibility you will ever buy — and it is the content no competitor can copy without admitting they never do it.

---

## Build order

**Phase 1 — weeks 1–2.** TikTok sandbox app and Instagram App Review submitted on day one; both have multi-week lead times and everything else is blocked behind them. Meanwhile: Angle Miner against the saved population, writing facts to a file. No video yet. Validate that the mined facts are actually interesting to a human.

**Phase 2 — weeks 3–4.** Scriptwriter, Visual Producer, Assembler. Render ten videos. Ship them manually. The agents produce, a person publishes.

**Phase 3 — weeks 5–6.** Claims Gate, Publisher, human-approval interrupt. Automate publishing behind the gate. Still one account, one platform.

**Phase 4 — weeks 7+.** Analyst, the `Store` feedback loop, second platform. Only now does the Director become genuinely autonomous over the week's plan.

**Do not** build the full eleven-agent graph before a single video has been posted by hand. The Angle Miner either produces facts that make people stop scrolling or it does not, and that question is answerable in week one with no agents at all.

---

## What will go wrong

**The sample floor will be the first thing someone wants to relax**, because the most striking deltas live in the thinnest cells. Put it in configuration, log every rejection, and review the rejections rather than the approvals.

**TikTok's daily cap is shared across clients.** If you ever add a second tool posting to the same account, both will start failing in ways that look like bugs.

**Trending audio will get you a takedown or a muted video** on a business account. Commercial library only.

**The Claims Gate will block things that are fine.** Accept that. A gate that never blocks anything is not a gate, and the asymmetry — a blocked good post costs one slot, a shipped bad claim costs the positioning — is heavily in favour of over-blocking.

**Token expiry at 24 hours** means an unattended weekend queue dies silently unless refresh is handled properly. Alert on refresh failure, not just on post failure.