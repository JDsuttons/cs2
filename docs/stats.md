# Stat definitions

The single definition of every stat. Each one is a DuckDB view in `data/cs2.duckdb`, built from the tables in `docs/data-capture.md`, counting live rounds only. Numbers in CAPITALS are named constants in one Python constants module; change them there, never inline.

Constants to start with: `TRADE_WINDOW_SECONDS = 5`, `FLASH_MIN_SECONDS = 1.0`, buy-type thresholds by team equipment value. These are our choices, not the game's; record any change in `docs/decisions.md`.

## Checked against the scoreboard

| Stat | Definition |
| --- | --- |
| Kills | Enemy kills; team kills neither add nor subtract |
| Deaths | All deaths, suicides and world deaths included, except deaths to the bomb |
| Assists | Times the player is `assister_steamid` on a kill, unless on the victim's team |
| Headshot kills | Enemy kills with `headshot` |
| Damage | Sum of capped damage to enemies |
| Utility damage | Capped damage to enemies from HE explosions and fire, not grenade impacts |

Nothing a player does while controlling a bot counts for them, and the bot's death is not theirs (`*_controls_bot`, docs/data-capture.md "Recipes"). `uv run cs2 check` compares all six with the game's totals for every ingested match and writes `data/check-report.csv`.

## Built on top

| Stat | Definition |
| --- | --- |
| ADR | Damage / rounds played |
| HS% | Headshot kills / kills |
| KAST | Share of rounds with a kill, an assist, survival, or a death that was traded |
| Trade kill | Killing the enemy who killed a teammate, within TRADE_WINDOW_SECONDS of that death |
| Traded death | A death whose killer is killed by a teammate within TRADE_WINDOW_SECONDS |
| Untraded death | A death that is not traded |
| Opening duel | The round's first kill: a win for the killer, a loss for the victim |
| Multi-kill round | Rounds with 2, 3, 4 or 5 kills by one player |
| Clutch | Player is the last alive on their side against 1 or more enemies; won if their side wins the round |
| Flash assist | `assistedflash` on a kill |
| Enemies flashed | Enemies blinded for at least FLASH_MIN_SECONDS |
| Team flashes | Teammates blinded for at least FLASH_MIN_SECONDS |
| Blind seconds per flash | Total enemy `blind_duration` / flashes thrown |

Every stat view returns one row per player per match with `match_id`, `steamid`, `name`, `map_name` and side splits (T, CT, total). Each stat shows its sample size (rounds, duels, attempts) beside it.
