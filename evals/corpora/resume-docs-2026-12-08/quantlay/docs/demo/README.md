# The guided demo

A visitor sent from another app (the live résumé) lands on quantlay.world with a **Start demo** button. The demo is a guided tour of the real site for someone weighing the work, such as a hiring manager or a design or engineering lead. It covers the UX and UI concept and the decisions behind it first, and the features along the way.

Code: `lib/features/demo/`:
- `demo_entry.dart`: the contract;
- `demo_script.dart`: the steps;
- `demo_controller.dart`: state;
- `demo_panel.dart`: the spotlight layer, the anchors and `DemoInsets`;
- `lib/theme/quantlay_coach_tokens.dart`: the spotlight's tokens.

Tests: `test/demo_test.dart`.

---

## 1. The entry contract

### The address

```
https://quantlay.world/?demo=tour&from=resume&return=<url-encoded page to come back to>
```

| Parameter | Required | Values | What Quantlay does with it |
| --- | --- | --- | --- |
| `demo` | yes | `tour` | Offers the demo: the landing's hero shows **Start demo** as its first action. An unknown value is ignored, and the plain landing shows. |
| `from` | no | `resume` | Names the sender at the end of the tour ("Back to the résumé"). An unknown value is ignored. |
| `return` | no | an absolute `http(s)` URL | The end of the tour offers it as **Back to the résumé**, but only when its origin is on the allow list (below). Anything else is dropped, so the parameter can never be used as an open redirect. |
| `step` | no | a step id (§3) | Starts the tour at once on that step, without the landing's button. Use it for "see the live engine"-style links from the résumé. An unknown id starts at the first step. |

Put the parameters in the address's own query, before any `#`. The site routes with `#/…`, and a query before the `#` stays in place while the visitor moves around the site. The same parameters inside the route (`/#/?demo=tour`) also work, but are not the contract's form.

### What happens

1. **Landing.** With `demo=tour`, the hero's actions become **Start demo** (filled, first) and **Open tonight's game** (outlined). "Explore the week" is dropped, because the tour covers it. Nothing starts until the visitor presses Start demo, unless `step` was given.
2. **The tour: a spotlight, not tooltips** (owner 2026-10-06: "no tooltips … text in the dim area … matching the site's theme tokens; make sure mobile can still see what is being explained").
   - **The spotlight.** The page dims, and the one part the step explains is cut out of the dim with a thin ring. The lit part stays live, so "try it" works; the dim takes no touches.
   - **What gets lit.** Each step lights something specific, such as the "72 in 100" block, the weather band, the first prop card, "Where the edge is", the team topics or the Ask button. Steps 12–13 light nothing and set their words over the whole page.
   - **The words.** They are set on the dim itself, with no card or tooltip, in the site's own type (the editorial serif for the title, the reading style for the body). A soft, edgeless shade under them keeps the page from showing through.
     - Wide screens: beside or above the lit part, wherever there is room.
     - Phones: across the foot, with the lit part scrolled into the top half and the light ending above the words. When the lit part starts low (the Ask button), the words go to the top.
   - **Pinned chrome.** On a phone, a lit part stops just below the page's pinned title and scene strip (`DemoInsets`), and nothing under them is lit.
   - **The word block.** It shows the tour's marks (done, this one, to come), the chapter and count, and Next · Back · Leave.
   - **Keys.** Arrow keys step, and Escape leaves.
   - **Screen readers.** While the tour is up they hear the tour alone; the page behind is hidden from them (`BlockSemantics`).
   - **Other overlays.** The floating Ask composer (wide) and the Ask pill (phone) step aside except on the Desk's step. On a phone, opening the Desk from that step sets the tour aside until the Desk closes.
   - **Theme.** Every colour and size comes from the theme's `QuantlayCoachTokens`: dim, shade, ink, quiet, accent, ring, action, inset, radius and measure. Each ink is stepped until it clears its contrast on the dim in both themes.
3. **The end.** Two actions:
   - **Back to the résumé** goes to `return` in the same tab;
   - **Keep exploring** closes the tour and leaves the visitor on the site.
4. **Leaving.** Leave (in the word block) or Escape closes the tour at any step. The landing still offers Start demo for the rest of the tab's visit.
5. **Reload.** The arrival and the current step are kept in this tab's `sessionStorage` (`quantlay.demo`, `quantlay.demo.step`), so a reload resumes the tour where it was. A new tab starts clean.

### What it never does

- **No tracking.** Nothing is sent anywhere: no analytics, no account, no cookie. Only `sessionStorage` is used, and it is gone when the tab closes. This follows the site's rule that accounts exist only for subscriptions.
- **No spending the visitor's questions.** The Desk's step opens the composer with a question in it ("Explain this matchup") but never sends it. Sending counts against the three free questions a day, like any visitor's.
- **Showcase game.** The game steps open this week's game with a reading whose sky paints the most picture: a forecast that turns, then falling weather, a night sky, then clear (`SceneTurns.picture`). It is never a roof or an empty sky, and the featured game wins a tie. The landing's card holds on its first game, which always has a sky, for the opening steps (owner 2026-10-06).
- **No staged data.** Every step shows the live site: this week's featured game, and a game in play if there is one. If no game is in play, the live step says so and shows the latest final that has a sky (how it ended beside what the sims said), else the showcase game (§3, step 9).

### The allow list for `return`

`DemoEntry.returnOrigins` holds:
- `http://localhost:3000` (the résumé's dev server; never a WiFi address);
- anything the build names with `--dart-define=QUANTLAY_DEMO_RETURN_ORIGINS=https://a.example,https://b.example`: CI passes the
  repository variable `DEMO_EMBED_ORIGINS` (the live résumé, `https://lcoleman.myliveresi.com`), the same variable axis-study
  and estate-dashboard read.

**When the résumé gets its domain,** add it to the web build's dart-defines in `.github/workflows/web.yml`, or to the list in `demo_entry.dart`.

### What the résumé should change

In `~/live_resume/src/lib/projects.ts`, the Quantlay page's demo button (`demo: { label: "Open quantlay.world", href: "https://quantlay.world" }`) becomes:

```ts
demo: {
  label: "Start the guided demo",
  href: "https://quantlay.world/?demo=tour&from=resume&return=" +
        encodeURIComponent("https://<résumé domain>/quantlay"),
},
```

Optional deep links, one per chapter:
- `…&step=live` for the live engine;
- `…&step=desk` for the Desk;
- `…&step=dots` for props.

**Leave the embedded landing alone.** The résumé's stage iframe at `quantlay.world/` should not carry `demo=`: it is read-only (`pointer-events: none`), and the tour belongs in the visitor's own tab.

---

## 2. The site, briefly (what the tour is built on)

- **The concept.** Every NFL game is simulated 8,192 times from the players up. Every number reads as a count "in 100": no odds, no prices, no EV. This is the owner's win-only rule: the site says how often something happens, never whether a bet is worth its price.
- **The surfaces.**
  - **Landing (`/`):** the hero card is the product in one card. It turns between games; no scene shows more than twice, and a roof-closed card never opens. A live variant reruns in play, and a call card follows the hero.
  - **This week (`/week`):** every game on one scroll, live first, with quick looks for the edge and tipping points.
  - **Game page (`/games?game=…`):** the scene header and team split, then the tabs Overview (Live while in play), Props, Flow, Teams, Players and Report.
  - **Model (`/model`):** how it is built and the track record.
  - **The Desk:** a tool-grounded chat. Wide screens show a floating composer that grows into its panel; phones show the Ask pill that grows into a full-screen sheet.
- **The design system.**
  - Material 3 is the guide: M3 Expressive shapes, emphasized easing, container transforms.
  - Every look is a theme token: bar tokens, spacing scale, type tokens, surfaces.
  - Graphic ink clears 3:1 contrast.
  - The dark theme is designed, not inverted.
  - Phones get straight bands; wide screens get cards and multiple columns.
  - Motion follows the weather board's rules: one moving layer, stop off screen, honour reduced motion.
- **Behind it.**
  - Flutter web.
  - A weekly sealed, content-addressed publication.
  - A live engine that reruns from the game state after every possession.
  - CI to a lab site, then promotion to production via Flux, on a three-node k3s cluster.

---

## 3. The script

The in-app words are in `demo_script.dart`, which is the source of truth; the table below summarizes them. The **presenter notes** are for walking an interviewer through it live: the deeper why, the trade-off and the evidence.

The self-guided tour takes about 6 to 8 minutes. A live walk-through with the notes takes about 12 to 15.

| # | id | Where | Title (in app) | Presenter notes |
| --- | --- | --- | --- | --- |
| 1 | `idea` | Landing, hero card | One game, played 8,192 times | Start with the product's one idea: simulate, then count. The hero is the product in miniature, so a first-time visitor gets the answer before any navigation. |
| 2 | `counts` | Landing, hero card | Counts, not odds | **Frequency framing:** natural frequencies beat percentages for comprehension (Gigerenzer). It is also a product ethic: the site never shows prices, EV or "value", by design. A count also carries its provenance ("in 100 sims"). |
| 3 | `scene` | Landing, hero card | The sky is the game's clock | **Weather is context, not decoration:** the band is the forecast across the four hours of the game. The quarter strip appears only when the weather turns. Rain speed follows the measured rate ("slow is honest"). A closed roof is deliberately quiet. Point out the six skies, each designed in light and dark. |
| 4 | `motion` | Landing, hero card | Motion that earns its place | **Restraint:** one flip every 8 s, and the call card below follows the hero's game. The rules came from watching it: never open on a grey roof, never the same sky three times, everything still under reduced motion and off screen. |
| 5 | `week` | This week | Every game on one scroll | **Progressive disclosure:** row → quick look in place → full page. The week page replaced a carousel because comparison needs everything on one scroll. Live games float to the top while in play. |
| 6 | `game` | Game, Overview | A page that reads top to bottom | **Question order:** who wins → where the edge is → where the points come from → what would tip it. The same blocks are one column on a phone and three on a wide screen; nothing hides behind a click. The team colours come from each team's own palette, adjusted until they read. |
| 7 | `tokens` | Game, Overview, "Where the edge is" | One visual language for every bar | **Systems thinking:** one token set (lead teal, other mineral, neutral grey, one soft track, three thicknesses) drives every bar. Each ink is computed to clear 3:1 contrast on its card (`clearOn`). The owner's rule is "update tokens, not components". |
| 8 | `dots` | Game, Props | Twenty dots instead of a curve | **Countable over continuous:** 20 dots, each one 5 sims, split at the line. No density to read. Markets are grouped in the books' order so bettors find things where they expect them. The past games against the same line put tonight's count in context. |
| 9 | `live` | A game in play, Live tab (else the latest final with a sky, else the showcase game) | Live games rerun from the exact state | **Live means rerun, not interpolate:** after every change of possession or score, from the real down, distance and clock, on 8,192 paths. The header carries the score and the ball; the scene follows the game clock; picks are counted live. With no game in play it opens the latest final: how it ended beside what the sims said before kickoff, which is the honest test of the model. |
| 10 | `teams` | Game, Teams | Dense data, one topic at a time | **Taming density:** coaches are modelled as people (play-caller, defense, head coach, flags), which makes hundreds of rows. Two endless columns became one topic at a time, with the two teams' blocks aligned side by side. Show Offense, then Coach. |
| 11 | `desk` | The Desk (composer opens on wide) | Ask in your own words | **Grounded AI:** the model may only state numbers from tools over the same sims (a grounding gate), and answers cite their facts. The interaction is a container transform: the composer grows into the panel (M3's search bar → search view). Phone: the pill grows into a full-screen sheet for the keyboard. |
| 12 | `trust` | Model page | Every read keeps its source | **Trust as UX:** a sealed, content-addressed week means every page reads the same forecast and a page never mixes runs. Releases go feature → lab → production through CI and Flux. The track record is a held-out season the model never saw. |
| 13 | `end` | Model page | That's the tour | The stack in one line: Flutter on M3, a simulation engine and live pipeline on a three-node Kubernetes cluster, an agent that answers only from its tools. Offer the return to the résumé, or let them explore. |

### Questions an interviewer may ask (prep)

- **Why Flutter for the web?** One codebase for web and the planned native apps, and pixel control for the charts and scenes. The costs were real and were dealt with: a phone memory budget, a decode limit of 512 KB on the main thread, and Safari background throttling.
- **How do you know the design works?**
  - Boards first (Claude Design canvases), then ports verified against the boards by pixel diff and Playwright screenshots on phone and desktop.
  - Every change goes through a test ratchet: a suite of 700+ tests with a known-failure list, and no new failures are allowed.
- **Accessibility?**
  - 3:1 graphic contrast computed per ink;
  - semantics labels on every chart ("57 of 100 sims");
  - reduced motion honoured everywhere;
  - text scaling up to 2×;
  - focus rings and keyboard paths (the demo itself steps with the arrow keys).
- **What would you do next?**
  - Accounts and the season pass on native apps (in-app purchase).
  - A pushed live feed instead of the 30 s poll.
  - A calibration view of how the counts land over the season.
