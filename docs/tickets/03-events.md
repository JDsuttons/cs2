# 03 Event tables

Blocked by: 02

## Do

Write `kills`, `damage`, `shots`, `blinds`, `utility`, `bomb` and `items` Parquet tables as specified in `docs/data-capture.md`, from one `parse_events` call. Add the common columns, text Steam IDs, `team_kill` and `suicide` flags on kills, `team_flash` and `self_flash` on blinds, site letters on plants, and `dmg_health_capped` and `is_utility` on damage using the capped-damage recipe.

## Done when

- On `g011-ANC`: 115 `player_death` events in total, and inside the live window the kills, deaths, assists, headshot kills and capped damage per player equal the scoreboard fields exactly; utility damage within 1 point (then fixed, ticket 05).
- Every kill row has a non-empty `weapon`.
- Counts on `g011-ANC` match the table in `docs/data-capture.md` before the live-window filter.
