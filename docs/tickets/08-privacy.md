# 08 Privacy controls

Blocked by: 06

## Do

- `--include-chat` and `--include-cosmetics` flags; both off by default, recorded in `meta.json`.
- `uv run cs2 forget <steamid>`: removes or blanks that Steam ID and name in every table of every match (keeping the other players' rows valid), rebuilds the catalogue, and logs the request with a timestamp in `data/forget-log.jsonl`.

## Done when

- After `forget`, a search of every Parquet file and the catalogue finds no trace of the Steam ID or its names, and the scoreboard check still passes for the other players.
- The default ingest of `g011-ANC` contains no chat text, crosshair codes or skin fields.
