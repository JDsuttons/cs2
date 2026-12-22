# Data capture

What ingest saves for each match, and the recipes that make it correct. Field names are `demoparser2`'s. Everything here was checked on `demos/g011-ANC.dem` with `demoparser2` 0.42.2 (Python); counts quoted are from that demo.

## Common columns

Every table carries `match_id` (SHA-256 of the demo file), `round` (live round number, from 1), `tick`, and `round_seconds` (seconds since that round's `round_freeze_end`; negative during freeze time). CS2 demos run at 64 ticks a second. Player columns are `steamid` (text) and `name`; event tables prefix them by role (`attacker_`, `user_` for the victim, `assister_`).

## Live match and rounds

- **Live window:** from the last `begin_new_match` tick to the `cs_win_panel_match` tick. Fall back to the last `round_end` when `cs_win_panel_match` is missing (truncated demos). Everything outside the window (warmup, knife round, post-match) is dropped from stat tables. On `g011-ANC` the window is ticks 2786 to 85544: 15 rounds, and kills, deaths, assists and headshots match the scoreboard for all 10 players.
- **Round numbers:** order the `round_end` events inside the window and number them from 1. The event's own `round` field counts the knife round, so it runs one ahead.
- **Round boundaries:** start = `round_start`, live = `round_freeze_end`, end = `round_end`, cleanup = `round_officially_ended` (fires twice per round; deduplicate). Kills after `round_end` but before the next round (exit kills) belong to the round that just ended.
- **Sides:** take each player's `team_num` (2 = T, 3 = CT) at the round's freeze end. Sides swap at half and in overtime.

`rounds` table: `match_id`, `round`, `start_tick`, `freeze_end_tick`, `end_tick`, `cleanup_tick` (null for the last round, which is never officially ended), `winner` (T or CT), `reason`, `t_score` and `ct_score` after the round, `t_team_clan_name` and `ct_team_clan_name`, and `bomb_site` (A or B) if planted.

- **Round 1's start** is the window start: its `round_start` fires a few ticks before the last `begin_new_match` (2783 against 2786 on `g011-ANC`).
- **Teams across halves:** the team on CT in round 1 is followed by its players' `team_num` at each freeze end, so halftime and overtime swaps need no rules. Overtime keeps sides into each new overtime and swaps at its halfway point: swaps after rounds 12, 27, 33 and so on (36 rounds on `g009-MIR`).
- **Score** counts round winners. It matched the parser's `team_rounds_total` at the last live `round_end` on every demo in the sample, including `g048-INF` (4 to 13) and `g056-NUKE` (13 to 10), which were blank only in the old Node CSVs.
- **Tick to round:** a round runs from its start tick to the tick before the next round's start, so exit kills stay with the round just ended. `cs2ingest.rounds.RoundIndex` maps any tick to `round` and `round_seconds`; ticks outside the live window get null.

## ticks

One row per live player per tick inside the live window (alive players only; dead players add rows with no information). Measured: 622,396 rows, about 17 MB of Parquet with zstd, 6 s to parse.

| Group | Fields |
| --- | --- |
| Position and movement | `X` `Y` `Z` `yaw` `pitch` `velocity_X` `velocity_Y` `velocity_Z` `is_airborne` `is_walking` `ducking` `duck_amount` `move_type` `last_place_name` |
| State | `health` `armor_value` `has_helmet` `has_defuser` `is_alive` `team_num` `flash_duration` `is_defusing` `in_bomb_zone` `in_buy_zone` |
| Weapon and aim | `active_weapon_name` `active_weapon_ammo` `total_ammo_left` `is_in_reload` `shots_fired` `accuracy_penalty` `aim_punch_angle` `is_scoped` `zoom_lvl` |
| Input | `usercmd_mouse_dx` `usercmd_mouse_dy` `usercmd_viewangle_x` `usercmd_viewangle_y` |
| Visibility | `approximate_spotted_by` `spotted` |
| Money | `balance` `current_equip_value` |

Notes:

- **Velocity** is only valid when consecutive ticks are requested. Sampled every 8th tick it read 2,000 against a true maximum of 250. Derive speed from positions on consecutive ticks if you ever sample.
- **Input fields** were present for every alive player on every tick of the fixture. Record their coverage per match in `meta.json`; other demo sources may lack them.
- **`approximate_spotted_by`** is the game's own approximation. Treat it as a hint until checked against line of sight.
- **Steam IDs** come back as numbers from tick data and as text from events. Convert to text at ingest.

## Event tables

Request all of these in one `parse_events` call with `player=["X","Y","Z","team_num","last_place_name"]` and `other=["total_rounds_played"]`. Each separate parser call rereads the file (about 0.5 s).

| Table | Source events | Notes | Count |
| --- | --- | --- | --- |
| `kills` | `player_death` | Weapon is `weapon` (not `weapon_killed_by`). Keep `headshot`, `penetrated`, `thrusmoke`, `attackerblind`, `attackerinair`, `noscope`, `assistedflash`, `distance`, `hitgroup`, `wipe`. Flag `team_kill` and `suicide` | 115 |
| `damage` | `player_hurt` | `health` is after the hit. Add `dmg_health_capped` (recipe below) and `is_utility` | 445 |
| `shots` | `weapon_fire` | Add the shooter's `yaw`, `pitch` and speed from `ticks` (ticket 04: needs consecutive ticks) | 2,628 |
| `blinds` | `player_blind` | `blind_duration` in seconds. Flag `team_flash` and `self_flash` | 145 |
| `utility` | `smokegrenade_detonate` `smokegrenade_expired` `flashbang_detonate` `hegrenade_detonate` `inferno_startburn` `inferno_expire` `decoy_detonate` | One table, `kind` column, `entityid` links start and end | 359 |
| `bomb` | `bomb_beginplant` `bomb_planted` `bomb_begindefuse` `bomb_defused` `bomb_exploded` `bomb_dropped` `bomb_pickup` | Take the site letter from the planter's `last_place_name` (`BombsiteA` or `BombsiteB`); the event's `site` is an entity ID | 82 |
| `items` | `item_pickup` `item_equip` `weapon_reload` `weapon_zoom` `player_jump` | `kind` column | about 5,600 |

Every event table keeps all the parser's columns, minus `total_rounds_played` (replaced by `round`) and the skin and item-ownership fields `weapon_itemid`, `weapon_fauxitemid`, `weapon_originalowner_xuid` and `ispainted`. Tables with several source events have a `kind` column holding the event name. Rows outside the live window are dropped; `meta.json` records the row counts before the filter (`event_counts_raw`). Also added: `team_damage` and `self_damage` on `damage`; on `bomb`, the event's `site` becomes `site_entity` and `site` holds the letter, taken from the planter's place for plants and from the round's plant for defuses and explosions.

On `g011-ANC` the live window keeps 106 kills, 426 damage, 2,603 shots, 145 blinds, 359 utility, 79 bomb and 5,423 item rows.

## scoreboard

The game's own `kills_total`, `deaths_total`, `assists_total`, `headshot_kills_total`, `damage_total` and `utility_damage_total` per player at the last live `round_end` tick: the ground truth for the checks (CLAUDE.md). Read in the same `parse_ticks` call as the round boundaries and the health before each hit.

## grenades

From `parse_grenades()`: one row per grenade per tick in flight. Of 1,049,373 rows returned, only 145,956 have a position; drop the rest. Keep `grenade_type`, `grenade_entity_id`, thrower `steamid`, `x` `y` `z`. The first and last rows per entity give throw and landing points; link to `utility` detonations by entity id and tick.

## economy

One row per player per round, at freeze end and at round end (`phase` column): `balance`, `start_balance`, `cash_spent_this_round`, `current_equip_value`, `round_start_equip_value`, `inventory`, `armor_value`, `has_helmet`, `has_defuser`, `ping`. Add `buy_type` (eco, force, full) from team equipment value, with thresholds in the constants file.

## meta.json

Demo file name, size and hash; `demoparser2` version; schema version; ingest time; header fields (`map_name`, `server_name`, `network_protocol`, `demo_version_name`, `patch_version`; FACEIT headers have no `network_protocol`, so it is null for them); live window (`start_tick`, `end_tick`, and which event set each: `begin_new_match` or demo start, `cs_win_panel_match` or the last `round_end`); round count; final score per side with the parser's `team_rounds_total` beside it; input-field coverage; row count per table.

## Recipes

**Capped damage.** `player_hurt` counts overkill: summed raw it was 21% above the scoreboard. For each hit, take the victim's `health` from `ticks` on the tick before; when several hits land on the victim in the same tick (20 rows on the fixture), apply them in event order and share the remaining health between them. Count only enemy hits inside the live window. This matched `damage_total` exactly for all 10 players.

**Utility damage.** Capped damage where `weapon` is `hegrenade`, `inferno` or `molotov`. Matched `utility_damage_total` to within 1 point per player; find and fix the remaining point.

**Kills.** Enemy kills inside the live window, minus team kills. Deaths include suicides and world deaths inside the window. Assists are `assister_steamid` on any kill in the window. All four matched the scoreboard exactly.

## Not captured by default

`chat_message`, `crosshair_code`, `weapon_skin`, `weapon_float` (privacy and irrelevance). `player_footstep` (sparse in GOTV demos: 479 in a 15-round match). `rank`, `rank_if_win`, `comp_wins` (zero in FACEIT demos; revisit for Valve demos). These were null throughout the fixture: `live_time_total`, `head_shots_total`, `WALK`.
