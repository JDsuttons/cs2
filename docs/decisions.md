# Decisions

Newest last. Add one when you make a choice someone could reasonably question later.

## 1. Python for ingest and analysis, TypeScript for the web (2026-12-21)

Measured on `g011-ANC` (8 GB machine): Python `demoparser2` parsed 41 tick fields for every tick, 28 event types and grenade paths in 8.8 s with a 1.6 GB peak. Node `@laihoe/demoparser2` parsing the same ticks in one call ran out of memory; chunked into 17 calls, 21 fields took 41 s at 1.6 GB, because the Node API returns one JavaScript object per row and each call rereads the file. Python returns Arrow-backed tables. The viewer and web app stay TypeScript. R is allowed later in `analysis/`.

## 2. Parquet per match plus a DuckDB catalogue (2026-12-21)

Both languages read Parquet; DuckDB queries it with no server. One folder per match keeps re-ingest and deletion simple. A hosted database comes with priority 4, fed from the same files.

## 3. Match ID is the SHA-256 of the demo file (2026-12-21)

File names are unreliable: `g053-DD2.dem` and `g054-ANC.dem` are the same Dust2 match. Hashing also makes ingest idempotent. A FACEIT or Valve match ID is stored alongside when known.

## 4. Capture everything at full tick rate, derive later (2026-12-21)

About 17 MB per match against 225 to 630 MB per demo. Demos from Valve expire after about a month and are large to keep, so anything not captured at ingest may be lost for good. Stats are views, so changing a definition never needs a re-parse.

## 5. Pin the parser and store its version per match (2026-12-21)

CS2 updates have broken parsers repeatedly (for example, the 2026-11-11 update). Upgrading the pin means re-ingesting and comparing the scoreboard report before and after.

## 6. Privacy defaults (2026-12-21)

All players in a demo are stored because stats need them. Chat, crosshair codes and skins are not captured by default. A delete-player command removes a Steam ID's data from every table. Public profiles will be opt-in.

## 7. Map images stay out of the repo (2026-12-21)

Radar images are Valve's assets. Load them from the user's CS2 install or a download script into `data/maps/`. Map coordinates (`pos_x`, `pos_y`, `scale`, level split heights) may be committed as small JSON.

## 8. Duplicate demos are reported on every run, never stored twice (2026-12-21)

A demo whose hash is already ingested under another file name prints `duplicate of <first file>` on every run, not `skipped`, so copies stay visible. The first file name seen (in sorted path order) is the one stored in `meta.json`. Each match folder is written to `.tmp-<hash>` and renamed into place; `meta.json` is written last, so a folder with `meta.json` is complete.

## 9. Checks across demos run on a sample of 15 (2026-12-22)

Running a check over all 80 demos takes several minutes even without tick data, and the full ingest far longer. Checks that tickets describe as "every demo in `demos/`" run over the 15 demos in `ingest/tests/sample_demos.txt` instead. The sample was picked to cover every case known to break things: the fixture, the overtime matches (the longest is 36 rounds), the two demos with a blank score in the old CSVs, the shortest match, the duplicate pair, both patch versions, every map, and both naming batches. Add a demo to the sample when it shows a new problem.

## 10. Teams are followed by their players, not by side-swap rules (2026-12-22)

Sides per round come from where most of round 1's CT players stand at each freeze end, rather than from rules for halftime and overtime. Swap rules differ between match configurations and would need updating when they change; following players works for any. Scores are counted from round winners, and the parser's own `team_rounds_total` is stored beside them in `meta.json` as a check. Schema version 2 adds `rounds.parquet` and these `meta.json` fields.

## 11. The game's scoreboard is stored per match (2026-12-22)

`scoreboard.parquet` keeps the game's `*_total` fields for each player at the last live `round_end`. The scoreboard check (ticket 05) then runs from stored files, with no need to parse every demo again, and the ground truth stays next to the tables it checks. It costs ten rows per match.
