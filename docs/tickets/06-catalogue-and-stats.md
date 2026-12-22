# 06 DuckDB catalogue and stat views

Blocked by: 04, 05

## Do

- `uv run cs2 catalogue` builds `data/cs2.duckdb`: a view per table over all match folders (`read_parquet` with a glob), plus `matches` and `players` (latest name per Steam ID, matches played).
- One view per stat group from `docs/stats.md`, every constant from the constants module.
- `uv run cs2 export-csv` writes the old three CSVs (header, kills, scoreboard) from the catalogue, now with player names, Steam IDs and weapons, for continuity.

## Done when

- A query returns one row per player per match for all 79 matches, with every stat in `docs/stats.md` and its sample size.
- Tests on small hand-made tables check trades, KAST, opening duels and clutches, including edge cases: a trade exactly at the window edge, a round with no kills, a team kill.
