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

One row per live player per tick inside the live window (alive players only; dead players add rows with no information). On `g011-ANC`: 622,398 rows, 9.1 MB of Parquet with zstd.

Columns: `match_id`, `round`, `tick`, `round_seconds`, `steamid`, `name`, then the fields below in order. Stored compactly: `X` `Y` `Z` and the velocities rounded to 0.1 units, `yaw` `pitch` and the `usercmd_viewangle_*` and aim-punch angles to 0.01 degrees, all float32; small nullable integers (some demos leave gaps); `aim_punch_angle` split into `aim_punch_x`, `aim_punch_y` and `aim_punch_z` (pitch, yaw, roll); `approximate_spotted_by` as a list of Steam IDs as text.

| Group | Fields |
| --- | --- |
| Position and movement | `X` `Y` `Z` `yaw` `pitch` `velocity_X` `velocity_Y` `velocity_Z` `is_airborne` `is_walking` `ducking` `duck_amount` `move_type` `last_place_name` |
| State | `health` `armor_value` `has_helmet` `has_defuser` `is_alive` `team_num` `flash_duration` `is_defusing` `in_bomb_zone` `in_buy_zone` |
| Weapon and aim | `active_weapon_name` `active_weapon_ammo` `total_ammo_left` `is_in_reload` `shots_fired` `accuracy_penalty` `aim_punch_angle` `is_scoped` `zoom_lvl` |
| Input | `usercmd_mouse_dx` `usercmd_mouse_dy` `usercmd_viewangle_x` `usercmd_viewangle_y` |
| Visibility | `approximate_spotted_by` `spotted` |
| Money | `balance` `current_equip_value` |

Notes:

- **Reading ticks** (decision 12): each `parse_ticks` call passes over the whole file (about 2 s on `g011-ANC`, more for bigger files) however few ticks it asks for, and its peak memory grows with the ticks it returns (about 15 MB per 1,000 ticks). One call over a 36-round match peaked at 4.5 GB, so the window is read in equal chunks of at most 50,000 ticks, each cut down to alive players with compact types before the next is read. Every player's team, score, health, scoreboard and money fields are kept only at the key ticks: freeze ends, round ends, and the tick before each `player_hurt`.
- **Velocity** is only valid when consecutive ticks are requested. Sampled every 8th tick it read 2,000 against a true maximum of 250. Derive speed from positions on consecutive ticks if you ever sample.
- **Speed check** (logged in `meta.json` under `checks`, not enforced): horizontal speed from positions on consecutive ticks of one player in one round, skipping ticks in the air, read before rounding (rounding to 0.1 units moves a one-tick speed by up to 9 units/s). The fastest was 250 on `g011-ANC` and 250 to 252 on 12 of the 15 sample demos; the other three had 2 ticks each over 260 (272, 277, 366), all one-tick jumps in position with the game's velocity spiking on the same tick: recording jitter, not running speed.
- **Input fields** were present for every alive player on every tick of the fixture and of the sample. `meta.json` records their coverage per match (`input_coverage`): the share of alive player-ticks where each is present and where it is non-zero; other demo sources may lack them.
- **`approximate_spotted_by`** is the game's own approximation. Treat it as a hint until checked against line of sight.
- **Steam IDs** come back as numbers from tick data and as text from events. Convert to text at ingest.

## Event tables

Request all of these in one `parse_events` call with `player=["X","Y","Z","team_num","last_place_name"]` and `other=["total_rounds_played"]`. Each separate parser call passes over the whole file (about 2 s on the fixture; decision 12).

| Table | Source events | Notes | Count |
| --- | --- | --- | --- |
| `kills` | `player_death` | Weapon is `weapon` (not `weapon_killed_by`). Keep `headshot`, `penetrated`, `thrusmoke`, `attackerblind`, `attackerinair`, `noscope`, `assistedflash`, `distance`, `hitgroup`, `wipe`. Flag `team_kill` and `suicide` | 115 |
| `damage` | `player_hurt` | `health` is after the hit. Add `dmg_health_capped` (recipe below) and `is_utility` | 445 |
| `shots` | `weapon_fire` | Adds the shooter's `user_yaw`, `user_pitch` and `user_speed` (horizontal, from the game's velocity) on the shot's tick, from `ticks` | 2,628 |
| `blinds` | `player_blind` | `blind_duration` in seconds. Flag `team_flash` and `self_flash` | 145 |
| `utility` | `smokegrenade_detonate` `smokegrenade_expired` `flashbang_detonate` `hegrenade_detonate` `inferno_startburn` `inferno_expire` `decoy_detonate` | One table, `kind` column, `entityid` links start and end | 359 |
| `bomb` | `bomb_beginplant` `bomb_planted` `bomb_begindefuse` `bomb_defused` `bomb_exploded` `bomb_dropped` `bomb_pickup` | Take the site letter from the planter's `last_place_name` (`BombsiteA` or `BombsiteB`); the event's `site` is an entity ID | 82 |
| `items` | `item_pickup` `item_equip` `weapon_reload` `weapon_zoom` `player_jump` | `kind` column | about 5,600 |

Every event table keeps all the parser's columns, minus `total_rounds_played` (replaced by `round`) and the skin and item-ownership fields `weapon_itemid`, `weapon_fauxitemid`, `weapon_originalowner_xuid` and `ispainted`. Tables with several source events have a `kind` column holding the event name. Rows outside the live window are dropped; `meta.json` records the row counts before the filter (`event_counts_raw`). Also added: `team_damage` and `self_damage` on `damage`; on `bomb`, the event's `site` becomes `site_entity` and `site` holds the letter, taken from the planter's place for plants and from the round's plant for defuses and explosions.

**Bot takeover.** A dead player can take control of a bot (seen on `g048-INF` and `g056-NUKE`, after a teammate disconnected). Events credit the bot's shots and kills to the player, who then dies twice in one round, while the player's own tick rows stay dead; the bot pawn's state is on the bot's row. So a shot fired on or after its shooter's death in that round has no `user_yaw`, `user_pitch` or `user_speed` (2.6% of shots on `g056-NUKE`, none on `g011-ANC`), nor does a shot whose event names no shooter. These rows are flagged `user_controls_bot`; see the recipe below for how the scoreboard treats them.

On `g011-ANC` the live window keeps 106 kills, 426 damage, 2,603 shots, 145 blinds, 359 utility, 79 bomb and 5,423 item rows.

## scoreboard

The game's own `kills_total`, `deaths_total`, `assists_total`, `headshot_kills_total`, `damage_total` and `utility_damage_total` per player at the last live `round_end` tick: the ground truth for the checks (CLAUDE.md). Read from the tick data's key-tick rows, with the round boundaries and the health before each hit.

## grenades

From `parse_grenades()`: one row per grenade per tick in flight. Of 1,049,373 rows returned on `g011-ANC`, only 145,956 have a position; the rest are dropped. None fall outside the live window.

`grenades` (flight paths): `match_id`, `round`, `tick`, `round_seconds`, `throw_id`, `grenade` (`smoke`, `he`, `flash`, `molotov` or `decoy`; molotov and incendiary share a class), `grenade_type` (the parser's class name), `grenade_entity_id`, `thrower_steamid`, `thrower_name`, `x` `y` `z` (0.1 units, float32).

`grenade_throws` (one row per throw): the same identity columns with `tick` as the throw tick, `throw_x/y/z` (first row), `land_tick` and `land_x/y/z`, `last_tick`, `path_rows`, and the linked `detonation` (event name), `detonation_tick` and `detonation_x/y/z`.

- **Throws:** entity ids are reused within a match (158 ids for 259 throws on the fixture), so a throw is a run of rows of one entity and one thrower with no gap over 32 ticks. A flight's rows can skip up to 5 ticks (most of all on `g080-anc`, where splitting at every gap cut smokes into pieces); a reused id comes back after 64 ticks or more. `throw_id` numbers throws by throw tick.
- **Landing** is where the grenade comes to rest: the first row from which it stays at its final position (within 0.05 units). Smokes and HEs keep reporting their resting position long after they go off (about 1,400 and 320 ticks), so the last row is not the landing. A grenade still moving on its last row, such as a flash going off in the air, lands on that row.
- **Detonation:** the `smokegrenade_detonate`, `hegrenade_detonate`, `flashbang_detonate` or `decoy_detonate` with the same entity id between the throw and 2 ticks after the last row. A molotov's fire is a new entity, so `inferno_startburn` is linked by thrower instead, 1 tick after the last row. On `g011-ANC` every smoke, HE, flash and decoy links, and 49 of 55 molotovs (the other 6 never caught fire: there are 49 `inferno_startburn` events). Landing and detonation points usually agree exactly, and at most about 23 units apart; a molotov's fire can start up to about 130 units from where the projectile stopped.

## economy

One row per player per round at freeze end and at round end (`phase` column): `match_id`, `round`, `phase`, `tick`, `steamid`, `name`, `team_num`, `side`, `balance`, `start_balance`, `cash_spent_this_round`, `current_equip_value`, `round_start_equip_value`, `armor_value`, `has_helmet`, `has_defuser`, `ping`, `inventory` (list of item names), `team_equip_value` and `buy_type`. 300 rows on `g011-ANC`.

- **`buy_type`** is the team's, from the sum of its players' `current_equip_value` at freeze end, on both phases' rows: `eco` below `ECO_MAX_TEAM_EQUIP_VALUE` (5,000), `full` from `FULL_BUY_MIN_TEAM_EQUIP_VALUE` (20,000), `force` in between (`cs2ingest.constants`, decision 13). Pistol rounds come out as `eco` (about 4,500 a team); tell them apart by round number.
- **`inventory`** is read in a `parse_ticks` call of its own at the snapshot ticks only (decision 12). Players who died hold nothing at round end.
- `start_balance` equalled `balance` at freeze end on every row of the sample: it is not the money the round started with.

## meta.json

Demo file name, size and hash; `demoparser2` version; schema version; ingest time; header fields (`map_name`, `server_name`, `network_protocol`, `demo_version_name`, `patch_version`; FACEIT headers have no `network_protocol`, so it is null for them); live window (`start_tick`, `end_tick`, and which event set each: `begin_new_match` or demo start, `cs_win_panel_match` or the last `round_end`); round count; final score per side with the parser's `team_rounds_total` beside it; event counts before the window filter; input-field coverage; sanity checks (`checks.ground_speed`); `ingest_stats` (seconds to parse and build, and the process's peak memory); row count per table.

## Recipes

**Capped damage.** `player_hurt` counts overkill: summed raw it was 21% above the scoreboard. A hit that leaves the victim alive (the event's `health`, after the hit, above 0) cannot overkill and counts in full. A killing hit is limited to the victim's `health` from the tick data on the tick before; when several hits land on the victim in the same tick (20 rows on the fixture), apply them in event order and share the remaining health between them. When the tick data has no living victim (a player the parser cannot name, or one controlling a bot, whose own pawn is dead), limit it to the victim's health after their previous hit that round, or failing that to 100. A victim with neither Steam ID nor name is a bot that replaced a disconnected player: it is absent from the tick data, so within a round all such victims are taken as one player (this made the last 5 damage differences in the sample exact). Count only enemy hits inside the live window.

**Utility damage.** Capped damage from HE explosions and fire (`weapon` `inferno`), leaving out grenade impacts. A grenade that hits a player in flight deals 1 damage under its own weapon name (`hegrenade`, `molotov`, `flashbang`...): the game counts it in `damage_total` but not in `utility_damage_total`. An HE's explosion damage lands on the thrower's `hegrenade_detonate` tick, so an `hegrenade` hit on any other tick is an impact; `molotov` and `incgrenade` hits are always impacts, as their fire hurts as `inferno`. `damage` flags them in `is_grenade_impact`. Counting the impacts made 4 players on `g011-ANC` 1 point high (3 HE and 1 molotov impact); without them all 10 match.

**Reading the game's totals.** `utility_damage_total` (unlike `damage_total`) is not updated until after the round ends: at a `round_end` tick it can still read the value from before that round. Compare round by round at the next round's freeze end, and the match total at the last live `round_end`, where it has caught up on every demo checked.

**Kills.** Enemy kills inside the live window. A team kill neither adds nor takes away a kill: the one team kill in the sample (an HE on `g053-DD2`) left the killer's `kills_total` unchanged.

**Deaths.** Every death inside the window, suicides and world deaths included, except deaths to the bomb (`weapon` `planted_c4`): the game does not count those, for CTs or for Ts caught by their own bomb (11 deaths on 6 sample demos).

**Assists.** `assister_steamid` on a kill, unless the assister is on the victim's team: the parser names a teammate of the victim when they damaged their own teammate, and the game gives no assist for it (3 on the sample).

**Bot takeover.** After dying, a player can take control of a bot teammate (on `g048-INF`, `g056-NUKE` and `g072-anu` in the sample, after a teammate disconnected). Events carry the player's own Steam ID, but the scoreboard credits them with none of the bot's kills, headshots or damage, nor with the bot's death; damage dealt to the bot counts for whoever dealt it. `kills`, `damage` and `shots` flag these rows in `attacker_controls_bot` and `user_controls_bot`: the event comes after the player's first death in the round and at or before their second. With no second death, only gun and knife events are flagged, because a dead player's grenade still burns and explodes as their own. Deaths in freeze time do not count as a first death: a player who dies then (a `world` death during a pause on `g037-ANC` and `g068-anu`) respawns.

**The scoreboard's tick.** The totals are read at the last live `round_end`. Events after it but inside the window (a `world` death before the win panel on `g048-INF`) are not on it, so the check counts events up to that tick only.

## Not captured by default

`chat_message`, `crosshair_code`, `weapon_skin`, `weapon_float` (privacy and irrelevance). `player_footstep` (sparse in GOTV demos: 479 in a 15-round match). `rank`, `rank_if_win`, `comp_wins` (zero in FACEIT demos; revisit for Valve demos). These were null throughout the fixture: `live_time_total`, `head_shots_total`, `WALK`.
