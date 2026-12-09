# Quantlay model: from players to one game

One model per outcome, all reading the same 8,192 simulated games, so player and team forecasts agree. Football is the test bed; the methods are the ones Leo used with data scientists at McKinsey. The chapter closes on a replay of one real drive, New York at Dallas in 2025: from each snap the model runs the rest of the game 96 times, and Dallas's chance of winning and the spread of final scores shift as the drive goes on. This note says what the "From players to one game" chapter of the portfolio says: what the model is made of, how it was tested, and what is still in progress.

## What the model is made of

Every forecast reads the same 8,192 simulated games per matchup. The boxes of the model map, top to bottom:

- **Data**. nflverse plays, PFF Premium, Next Gen Stats, FTN, rosters and injuries, pulled on a schedule timed to when each source updates. A game that has kicked off is never rewritten.
- **Player niches**. Each player is a distribution over his unit’s measures, built from PFF, Next Gen Stats and FTN numbers for each game and weighted by usage. Players add into units; units multiply into teams.
- **Staff and context**. Head coach and play caller tendencies, penalties and officiating crews, the trenches, and game script.
- **Outcome models** (Drive scoring, Volume and yards, Touchdown order, Sacks and INTs). One model per outcome family: drive scoring, player volume and yards, touchdown order, sacks and interceptions.
- **One population**. 8,192 simulated games per matchup. Every forecast reads the same games, so a player’s stats and his team’s score never disagree. Player ties: each player’s yards are tied to his team’s points in the same simulated game, using 2023–24 rank correlations: passers 0.48, rushers 0.25, receivers 0.22.
- **Forecasts**. One forecast document per game, with a row for each player, team and the game itself, for every target and horizon.
- **Live reruns**. 2,048 or 8,192 reruns from the current game state, with the same random draws each time, so only the game state changes the answer.
- **Settlement check**. Once a game is final, the stats the model forecast are set beside what actually happened, quarter by quarter and player by player.
- **Other engines** (TensorLens graph network). The TensorLens graph network fills the same forecast contract for each game as this model, so either can be swapped in without changing the site’s backend. The trajectory simulator that works play by play is a separate research model.

## How it was tested

The graph network had 7% lower error than Kumo-Tabular on 17 games held back from training. Average error score across 316 targets and horizons, lower is better. The 17 games were left out of training and model selection, but were seen in an earlier run.

- Graph network, base profiles: 0.218
- Graph network, plus Kumo features: 0.219
- Graph network, plus 476 raw measures: 0.220
- Profile averaging, plus raw measures: 0.224
- Profile averaging, base profiles: 0.225
- Kumo-Tabular alone: 0.235

The graph network (0.218) had 7% lower error than Kumo-Tabular alone (0.235) and 3% lower error than averaging player profiles (0.225), on 17 games held back from training. Passing information between matched units beats averaging player profiles, and adding Kumo features or raw measures to the graph does not help. Adding 476 raw measures made the graph about 1% worse (0.220), and the chapter shows that result because one that did not help is part of the case. The test: physicsnemo_tensorstore_experiment.ipynb, sections 9 and 12 · test period, 17 games, 143,363 shared rows.

Unit matchups: measured. Information passes between each matched pair. On 17 games held back from training, this lowered error 3% against averaging player profiles. Those games were left out of training and model selection, but they had been looked at in an earlier run. The notebook’s own words: “a predictive comparison, not evidence of player chemistry.” One player can count in several units.

## What is still in progress

- **Live loop** (in progress). Trained as a separate candidate on completed plays only. Final scores, season totals and EPA never enter. Not in production; no published results yet.
- **Outcomes** (partly in progress). Forecasts for each target are trained and tested. Joint distributions and calibration are not established yet.

The chapter draws the boxes that are still in progress with a dashed outline and names the status in words beside the switcher.

## What to check

Each claim names where Leo can open it in an interview.

- **Game simulator**: One model per outcome family on the same simulated games. 8,192 games per matchup. How to check: src/hypervolume/population.py.
- **Player niches**: Players add into units; units multiply into teams. 3 data sources: PFF, Next Gen Stats, FTN. How to check: src/hypervolume/player_niche_hypervolume.py.
- **Graph network**: PhysicsNeMo graph over players, unit matchups and coaches. 7% lower error than Kumo-Tabular. How to check: physicsnemo_tensorstore_experiment.ipynb, section 9.
- **Forecast contract**: Every engine fills one contract for each game. 2 engines today. How to check: src/engines/contract.py.

Where each fact comes from. The quantmodel repository: main at commit 6d53a99, and the branch codex/tensorlens-db-transport-authority at commit 8d6985c, both read on December 8, 2026.

- One model per outcome family; 8,192 simulated games; player ties 0.48, 0.25, 0.22: src/hypervolume/population.py and src/hypervolume/README.md.
- Player niches from PFF, Next Gen Stats and FTN; the add and multiply rule: src/hypervolume/player_niche_hypervolume.py.
- One forecast contract, swappable engines: src/engines/contract.py.
- Live reruns of 2,048 or 8,192 with the same random draws: docs/LIVE_CONTRACT.md in the quantlay-agent repository.
- The graph network against Kumo-Tabular and against averaging, on 17 games held back from training: notebooks/physicsnemo_tensorstore_experiment.ipynb, sections 9 and 12.
- The unit matchups, live loop and outcomes views: screenshots in experiments/physicsnemo_tensorstore/ on the branch.
- The rules of the model that runs during a game: src/__v2/tensorlens_ml/prefix_source.py and train_prefix.py on the branch.
- The possession replay: notebooks/play_tensor_observatory.ipynb, section 12.

## What the chapter leaves out

It makes no claims about odds, prices or market results, and it does not show the production model's 2025 validation numbers. Quantlay is work from Leo's development lab, not a business.
