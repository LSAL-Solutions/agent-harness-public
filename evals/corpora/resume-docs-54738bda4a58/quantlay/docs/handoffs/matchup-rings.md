# Matchup rings: the between-team read in the game reading

Owner, 2026-09-30:
- Put the between-team read (TRENCH_OUT_INTEGRATION_V1's directional integral on the shared contact axes) into the readings and the Desk.
- Show it with a graph on the Overview tab.

It explains where each offence's points come from in this matchup. It is not a pick and never stands against the line: the walk-forward shows it adds 0 to the market. It carries no final score, so it can't contradict the forecast the page already shows.

## Where it lives

`reading.matchupRings`, one optional block per game in the published reading (`QuantlayGameReadingV1`, built by `quantmodel/src/hypervolume/reading.py`). A reading without the block is valid: older weeks and failed builds simply don't have it. Consumers show the no-data state; they do not hide the section.

```jsonc
"matchupRings": {
  "version": 1,
  "asOf": "2026-10-04T17:00:00Z",           // kickoff; only games strictly before it were read
  "through": {"season": 2026, "weeks": [1, 2, 3]},
  "provisional": true,
  "note": "Where each offence's points come from against this defence. Explains the matchup; not a pick.",
  "summary": [                                 // 2-4 plain sentences for the whole game, every number from below
    "Atlanta should keep Penix clean: its line and New Orleans' rush both point to fewer pressures than usual."
  ],
  "directions": [                              // exactly two: home offence first, then away offence
    {
      "offence": "NO", "defence": "ATL",       // team codes as elsewhere in the reading (home offence first)
      "totalPts": 1.2,                         // sum of rings[].pts: this matchup's push on the offence vs an average one
      "rings": [                               // always four, from the line out, in this order
        {
          "ring": "line",                      // line | run | pocket | coverage
          "label": "At the line",              // At the line | Run game | In the pocket | In coverage
          "offenceUnit": "Offensive line",     // what meets here (reader words)
          "defenceUnit": "Pass rush and front",
          "offencePts": 0.3,                   // the offence's usual, in points vs league
          "defencePts": 0.2,                   // what this defence usually allows, in points vs league
          "carriedPts": 0.0,                   // pushed outward from the rings inside it (0 for the line)
          "pts": 0.5,                          // offencePts + defencePts + carriedPts
          "measures": [                        // 2-3 football numbers behind the ring
            {"key": "pressure_rate", "label": "Pressure", "unit": "pct",   // pct (0-1) | yds | sec
             "offence": 0.276, "defence": 0.267, "matchup": 0.244, "league": 0.298,
             "offenceWantsHigher": false}
          ],
          "untracked": 0.0                     // share of this ring's usage read from a prior (rookies, new players)
        }
      ],
      "lines": ["…"]                           // 2-4 sentences for this offence, every number from above
    }
  ]
}
```

## Rules

- **Points.** The directional read: z = league + (offence usual − league) + (defence allows − league), carried inside out. `pts` per ring is that ring's contribution to the offence's points against an average matchup. The home shift is not in it.
- **Sums hold.** Each ring's `pts` = offencePts + defencePts + carriedPts, and `totalPts` = Σ rings[].pts, both within 0.05.
- **No score.** No absolute points, margin or total appear in the block. The page's forecast stays the only score. Totals especially must never be read from here.
- **Reader words only:** profile, style, usual, allows. Never hypervolume, niche, integral, ring maths, logZ or d2.
- **As-of.** Only games strictly before kickoff. From 2026-09-30, 2026 in-season player data is included (PFF, FTN and NGS; FTN defense lags about a week).
- **The Desk** quotes `summary` and `lines`, and the ring numbers as facts. It never uses the block to disagree with the line. On totals it defers to the market.

## Owners

- quantmodel: builds the block in the reading and republishes through the normal pipeline.
- quantlay: parses it (`lib/features/reading/game_reading.dart`) and draws "Where the points come from" on the Overview tab.
- quantlay_agent: turns it into Desk facts.
