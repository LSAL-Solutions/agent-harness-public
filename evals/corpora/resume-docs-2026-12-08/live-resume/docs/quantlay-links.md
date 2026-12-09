# Links the résumé needs from Quantlay

For the Quantlay session, from the live résumé session. The Desk link (quantlay#42) works on the résumé's Quantlay Ask page. This asks for a few more links of the same kind.

## Why

The résumé's Quantlay pages embed quantlay.world, read-only, in a "stage" that moves through three scroll stops.

Each stop can open a different screen. The stage changes only the part of the URL after the `#`, so the app routes there itself and plays its own transition. Today only these can be linked:

- the game, with `game=`;
- the Desk, with `ask=`;
- the model page's rooms, with `room=`.

Leo wants the stage to show more of the product: player profiles, the team view and the game's other tabs.

## What's needed

1. **`tab=`** on the game page: `#/games?game=<id>&tab=overview|props|flow|teams|players|report` opens that tab. Without `game`, the lead game opens on that tab.
2. **`player=`**: `#/games?game=<id>&player=<player id>` opens that player's profile on the game.
   - It would also help to accept `player=lead`, meaning the game's first "props to watch" player, so the résumé never pins a player ID that changes weekly.
3. **`team=`**: `#/games?game=<id>&team=home|away` opens that team's view on the game.
4. **In-app routing.** Changing any of these after the `#` routes inside the running app, without a reload, as `game` and `room` already do.

The same rules apply as for `ask`: links only open screens, nothing is sent, and nothing is stored about the visitor.

## How the résumé will use them

- **Models page:**
  - Arrive: the reading (Overview).
  - Inspect: one number and its worlds, as the lead player's profile with that prop's 100 simulated games as dots.
  - Reveal: the model page's "How it works" room.
- **Quantlay page:** while the stage is pinned, it can cycle the landing card, then a team view, then a player profile.
