# Plan

Target: a Python ingest pipeline that parses each CS2 demo once, keeps everything, and feeds a stats layer and a TypeScript 2D viewer. Built so it can go public later.

## Where the repo starts

A Node tool (`src/run.js`, `src/batch.js`) that writes three CSVs per demo: match header, kills, end-of-game scoreboard. 80 FACEIT demos (April to May 2025) sit in `demos/`. Known problems in its output:

| Problem | Effect | Fix (ticket) |
| --- | --- | --- |
| Scoreboard rows carry no player name or Steam ID | Stats can't be tied to a player | Keep `name` and `steamid` everywhere (03, 06) |
| Kill weapon read from `weapon_killed_by` | Blank on all 13,336 kill rows | The parser's field is `weapon` (03) |
| Knife round, warmup and post-match deaths counted | Deaths exceed the scoreboard in all 80 matches | Live-match window (02) |
| Damage summed straight from `player_hurt` | 21% above the scoreboard on `g011-ANC` | Capped damage recipe (03) |
| `g053-DD2` and `g054-ANC` are the same file | One match counted twice | Hash-based match ID (01) |
| `team_rounds_total` blank on `g048-INF` and `g056-NUKE` | Final score missing | Score from the rounds table (02) |
| No round, side, position or tick context | Most stats beyond K/D impossible | Rounds and ticks tables (02, 04) |
| Parser 0.38.3 (April 2025) | Predates several CS2 format changes | Pin 0.42.x, store version (01) |

## Target layout

```
CLAUDE.md
README.md
pyproject.toml          uv workspace root
ingest/                 Python package `cs2ingest`: parse demos into Parquet, build the DuckDB catalogue
  src/cs2ingest/
  tests/
analysis/               Python notebooks and scripts that read the catalogue (R allowed later)
web/                    TypeScript viewer and web app (priority 3)
docs/
demos/                  gitignored
data/                   gitignored
  matches/<match_id>/   one Parquet file per table + meta.json
  cs2.duckdb            catalogue: views over all matches + stat views
```

## Priorities

1. **Capture everything, correctly** (tickets 01 to 08). Every table in `docs/data-capture.md`, every stat in `docs/stats.md`, checked against the scoreboard on all demos.
2. **Use the data** (ticket 09 starts it). Options, in suggested order:
   1. Profile and match report: core stats by map, side and match, with trends.
   2. Round review: why rounds were lost (untraded deaths, distance to nearest teammate, utility unused at death, buy decisions), each finding linked to the viewer.
   3. Positioning: heatmaps by place, death spots, setups by side and buy.
   4. Utility: personal lineup library, enemy blind seconds per flash, team flashes.
   5. Aim and movement: time to damage, speed when shooting, crosshair angle on first sight. Needs checks that mouse and visibility fields are reliable.
   6. Win probability and round swing: needs a model trained on many rounds; 79 unique matches give about 1,700.
   7. Scouting: another team's tendencies; needs their demos.
3. **Viewer** (tickets 10 to 12). Map data and transform, per-round export, Canvas player with layers. First milestone: one Ancient round playing smoothly with players on the floor.
4. **End to end** (ticket 13). Upload or drop a demo, parse server-side with the same ingest code, view in the browser. Parse on the server: demos are 225 to 630 MB and the in-browser parser build (`demoparser2` on npm, 0.15.0) dates from December 2023.

## Ready for going public

- Store all players, but detailed profiles are for people who sign up. Provide a delete-player command (ticket 08).
- Chat, crosshair codes and skins off by default.
- Check UK data protection duties (ICO registration, privacy notice) before launch.
- Choose a licence before the repo goes public (`package.json` says `UNLICENSED`; the parser is MIT).
- Radar images are Valve's: never in the repo; load from local game files or a download script; check terms before hosting.
- FACEIT Downloads API needs an application; Valve share-code sync needs a Game Coordinator bot (undocumented, check Steam's terms).
- Pin the parser, store its version per match, re-ingest when it changes.
- Add a few recent FACEIT demos and at least one Valve Premier demo to the test set; all current demos are FACEIT, April to May 2025.
