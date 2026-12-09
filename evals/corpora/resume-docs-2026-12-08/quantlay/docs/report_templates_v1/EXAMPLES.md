# The reports, as a reader would experience them

**SYNTHETIC EDITORIAL DEMO.** Dallas–Philadelphia, every score, play, price, probability and timestamp below are invented. No real simulation was run. These are original Quantlay drafts, not quotations from Stephen A. Smith, Skip Bayless, Greg Olsen, Mina Kimes, ESPN or FOX. The compact examples demonstrate the templates; production word budgets can expand when more evidence merits it.

The underlying records are in [fixtures.json](fixtures.json). Evidence notes represent expandable source details in the proposed app. The article stays readable without exposing internal IDs.

## Pregame

### Philadelphia has the edge; Dallas has a way in

*The Eagles are the more likely winner in this sample forecast. Their price asks a harder question.*

Philadelphia starts with the stronger forecast, but Dallas has a clear question to put to that advantage: can the Eagles keep their passing game on schedule when the quarterback is under pressure? That is the matchup to watch early. If Philadelphia moves the ball without repeatedly needing a difficult third-down conversion, the favorite can play the game it wants. If protection becomes the story, Dallas has a route into a closer contest.

Quantlay's sample forecast gives Philadelphia a 58% chance to win. That supports calling the Eagles the favorite; it does not make every Philadelphia bet attractive. The distinction shows up at the spread. Philadelphia is laying 3.5 points at -110, while the sample model has the Eagles covering in 51% of games. That payout requires about 52.4% successful non-push settlements to break even. The football preference is Philadelphia. The quoted spread does not offer a demonstrated advantage.

The total presents a similar problem. At 47.5, the sample probability of going over is 48%, with both sides priced at -110. Neither side clears that break-even rate. This is a game to understand before it is a game to bet.

Dallas's countercase is to make the favorite uncomfortable early and keep the result within one possession. That is a hypothesis to test, not an observed weakness established by this fixture. Watch Philadelphia's pressured dropbacks and drive outcomes. A score alone will not tell us whether the opening read is holding up.

Evidence: `pregame-win`, `pregame-market`; spread/total calculations in `SAMPLE_REPORT_pregame`. Pressure discussion is an explicitly labeled editorial hypothesis; no scheme or tracking claim is made.

## End of Q1

### The Eagles lead, but Dallas is reaching the quarterback

*Philadelphia 7, Dallas 3. The scoreboard favors the Eagles; their protection remains the question.*

Philadelphia has the lead and the biggest offensive play so far: a 45-yard completion on its touchdown drive. Dallas answered with a field goal. That is the opening score, but the more useful detail for the next quarter is how often the Eagles' quarterback has had to work under pressure.

Dallas has pressured four of Philadelphia's ten dropbacks, with one sack. Ten dropbacks are too few to declare that the pass protection is broken. They are enough to keep the pregame pressure question alive. The long completion matters, and so does what Philadelphia produces on the possessions that do not contain one.

The sample live forecast raises Philadelphia's win probability from 58% to 65%. The market has moved too: the Eagles now lay 5.5 at -110. At that exact line, the sample cover probability is 50%. A stronger chance of winning has arrived with a more demanding spread, leaving no modeled advantage at the posted payout.

The next test is whether Philadelphia can sustain drives while reducing those disrupted dropbacks. If it can, the lead will have a firmer foundation. If the pressure persists, Dallas still has a way to make this uncomfortable.

Evidence: `q1-score`, `q1-pressure`, `q1-events`, `q1-win`, `q1-market`, `q1-change`; calculations in `SAMPLE_REPORT_q1`.

## Halftime / end of Q2

### Dallas has changed the game Philadelphia wanted to play

*Dallas 13, Philadelphia 10. The Eagles' problem is now visible across a half, though the Cowboys' lead remains narrow.*

Dallas has given Philadelphia something more substantial to solve than a bad opening possession. The Cowboys have pressured eight of the Eagles' nineteen dropbacks and collected three sacks. Philadelphia also lost a fumble at its own 35, and Dallas turned that short field into a field goal. The lead has both a pressure story and a field-position story; it should not all be credited to one cause.

The consequence is a different second-half outlook. Philadelphia entered as the more likely winner, with a 58% sample win probability. From this halftime state, that estimate is 46%. The Eagles can still win, but the original forecast no longer describes the game in front of them.

Dallas should not mistake a three-point lead for control of the afternoon. Philadelphia needs one productive possession to change the scoreboard. Its immediate test is whether it can turn more dropbacks into useful offensive plays. Faster answers or extra protection could be options; the available evidence does not tell us which calls the staff has made or how a change would perform.

The sample live market makes Dallas a 1.5-point favorite at -110. The model covers that exact Dallas line in 50% of outcomes, below the payout's break-even rate. The total is now 46.5; the sample over probability is 49%, which offers no clear advantage either. These are new contracts. Their probabilities should not be compared directly with the old 3.5-point spread or 47.5-point total as though only the forecast changed.

The second half turns on whether Philadelphia can produce sustained offense without giving Dallas more short fields. The Cowboys have challenged the pregame thesis. They have not finished the job.

Evidence: `half-score`, `half-pressure`, `half-events`, `half-win`, `half-market`, `half-change`; calculations in `SAMPLE_REPORT_half`. Suggested adjustments are possibilities, not observed or simulated changes.

## End of Q3

### Philadelphia steadies the offense and retakes the lead

*Philadelphia 20, Dallas 16. The response is visible in the possessions and the pressured dropbacks.*

Philadelphia has supplied the answer the halftime report was waiting for: two scoring drives, a touchdown and a field goal, and a lead heading into the fourth quarter. The Eagles allowed pressure on two of ten third-quarter dropbacks, compared with eight of nineteen in the first half. That is a better quarter of results. Without charted protection calls, it does not establish exactly what the offense changed.

The sample forecast now gives Philadelphia a 66% chance to win. Dallas remains close enough for one touchdown to reverse the lead, so the Eagles' recovery should not be written as a finished result.

The sample market is Philadelphia -4.5 at -110. The model's 53% cover estimate is slightly above the 52.4% break-even rate, but the illustrative uncertainty band runs from 48% to 58%. That spans both an unattractive price and an attractive one. The honest market read is that the point estimate is mildly favorable while the evidence does not establish a reliable advantage.

The fourth-quarter question is whether Philadelphia can sustain the improvement long enough to close. Dallas's route is still available; it needs another disruption or a productive scoring possession, rather than a repeat of the first-half narrative alone.

Evidence: `q3-score`, `q3-pressure`, `q3-events`, `q3-quarter-pressure`, `q3-win`, `q3-market`, `q3-change`; calculations and illustrative uncertainty in `SAMPLE_REPORT_q3`.

## End of Q4 — regulation

### Four quarters have settled nothing

*Dallas 23, Philadelphia 23. The fourth-quarter comeback sends the game to overtime.*

Dallas scored a touchdown in the fourth quarter, Philadelphia added a field goal, and the teams have reached the end of regulation tied. The Eagles' third-quarter recovery was real in the score and the drive results. It was not enough to settle the game.

Philadelphia has now allowed pressure on fourteen of forty dropbacks, with four sacks. That provides context for the afternoon, but an overtime forecast needs the actual next state and the correct overtime rules. Those inputs have not been admitted in this example, so Quantlay has no updated probability to publish yet.

The sample market is suspended. There is no current executable quote to evaluate. The report can still tell the reader where the game stands: tied after regulation, with the earlier forecasts preserved and the next prediction waiting for a supported overtime state.

Evidence: `q4-score`, `q4-pressure`, `q4-events`; unsupported forecast and suspended-market fields in `SAMPLE_REPORT_q4`. This checkpoint requires the proposed UI/contract extension.

## Final

### Philadelphia wins the game; Dallas covers the opening spread

*Philadelphia 26, Dallas 23 in overtime. The favorite survives a game that stayed difficult.*

Philadelphia won on an overtime field goal after Dallas erased the Eagles' third-quarter lead. The result resolves the game, but it also sharpens the distinction the pregame report made: picking the more likely winner and finding an attractive spread are separate decisions.

The final margin is three points. Under the sample full-game rules, Philadelphia -3.5 loses and Dallas +3.5 wins. The game finished with 49 points, so over 47.5 wins with overtime included. Those are settlements of the original contracts, not an evaluation at whichever live line happened to be available later.

The football account was less straightforward than “the favorite won”. Dallas made pressure a recurring issue, led at halftime and forced overtime. Philadelphia produced a better third quarter, retook the lead and ultimately finished the game. The available play and stat records support that sequence; they do not establish an unseen schematic explanation.

The pregame forecast remains 58% for a Philadelphia win and 51% for Philadelphia covering 3.5. The first outcome happened; the second did not. Neither observation proves the model was well calibrated. What this game offers is a specific review question: did the live model respond appropriately to the pressure, field position and subsequent recovery? That question belongs in the broader forecast review, alongside comparable games.

Evidence: `final-score`, `final-pressure`, `final-events`, `final-game-arc`, `final-settlement`, original forecast and quote records in `SAMPLE_REPORT_final`.

## Same halftime evidence, four editorial openings

These modes are Quantlay's own abstractions. The reference analysts are examples of sports commentary to study, not claimed authors of the sentences below. All four openings use `half-score`, `half-pressure`, `half-events` and the same market/forecast packet.

**Editorial — lead with accountability.**

Philadelphia has spent a half asking its quarterback to survive trouble. Eight pressured dropbacks and three sacks explain why the Eagles have work to do. They can still win this game, but being the pregame favorite is no longer an argument on its own.

**Countercase — challenge the apparent verdict.**

Before this becomes a story about Dallas taking over, look at the margin: three points. The Cowboys have created problems, but a short field helped build the lead. Philadelphia is one good possession from changing the score, even with its protection unresolved.

**Matchup — explain the observable mechanism.**

The most useful halftime number is eight pressured dropbacks out of nineteen. Philadelphia is struggling to turn enough passing opportunities into comfortable offense. What it does next matters more than guessing at a protection adjustment we cannot verify.

**Market — separate the football read from the payout.**

Dallas has moved into the favorite's position, but the sample price has caught up with that story. At Cowboys -1.5 and -110, a 50% cover estimate is not enough. Believing Dallas can finish this game does not require liking the available spread.

## A report directed by user intent

User: **“If Dallas leads at halftime, what happens to Philadelphia winning and over 47.5?”**

Resolved interpretation: pregame hypothetical; Dallas leads by any amount at the half; full-game Philadelphia win and over 47.5, including overtime. No player input changes. This generic future condition is different from the exact observed 13–10 halftime state used above.

### A Dallas halftime lead changes the shape of the game

In this synthetic joint distribution, Philadelphia's win probability falls from 58% to 37% when we restrict the question to games where Dallas leads at halftime. The over moves the other way, from 48% to 55%.

That says the condition is associated with a more favorable scoring outcome for the over and a less favorable winning outcome for Philadelphia. It does not, by itself, tell us why. A claim that the Eagles throw more while chasing would need usage or trajectory evidence too.

The chance of **both** Philadelphia winning and over 47.5 is 22% under the condition. That is counted jointly; it is not the product of the separate probabilities. The fixture contains 1,600 qualifying worlds from 10,000 eligible synthetic worlds. Those counts illustrate the denominator and dependence, not real model accuracy or a production path target.

There is no ticket payout or validated uncertainty estimate in this example, so it supports a scenario explanation, not a value recommendation. A production version would also show whether this condition has sufficient support and whether its conditional probabilities have been qualified.

Evidence: `SAMPLE_SCENARIO_HALFTIME`; underlying joint counts and calculation outputs in `fixtures.json`.
