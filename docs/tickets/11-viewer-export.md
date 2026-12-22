# 11 Per-round viewer export

Blocked by: 10, 03

## Do

`uv run cs2 export-viewer <match_id>` writes `data/viewer/<match_id>/match.json` (map, teams, players, rounds, score) and one compressed file per round: each player's radar position, yaw, health, armour, weapon and alive state at 16 samples a second, plus kills, damage, blinds, utility, bomb events and grenade paths with tick offsets. Define the format as a JSON Schema in `web/schema/` so the TypeScript side can type it.

## Done when

A round file loads in a short Node or browser script, validates against the schema, and its sample count equals round length x 16.
