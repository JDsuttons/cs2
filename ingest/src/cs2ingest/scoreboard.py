"""The game's scoreboard and the same stats rebuilt from event tables.

The game's `*_total` fields at the last live round_end are the ground truth for every stat
built from events (CLAUDE.md). Definitions from docs/stats.md, "Checked against the
scoreboard".
"""

import pandas as pd

from cs2ingest.parse import SCOREBOARD_FIELDS

# Our stat name to the game's field.
STATS = {
    "kills": "kills_total",
    "deaths": "deaths_total",
    "assists": "assists_total",
    "headshot_kills": "headshot_kills_total",
    "damage": "damage_total",
    "utility_damage": "utility_damage_total",
}
assert set(STATS.values()) == set(SCOREBOARD_FIELDS)


def game_scoreboard(sampled_ticks: pd.DataFrame, rounds: pd.DataFrame) -> pd.DataFrame:
    """One row per player on T or CT at the last live round_end, with the game's totals."""
    last_end = int(rounds["end_tick"].iloc[-1])
    at = sampled_ticks[(sampled_ticks["tick"] == last_end) & sampled_ticks["team_num"].isin([2, 3])]
    out = at[["steamid", "name", "team_num", *SCOREBOARD_FIELDS]].copy()
    out["steamid"] = out["steamid"].astype("string")
    out["name"] = out["name"].astype("string")
    out.insert(0, "tick", last_end)
    for col in ["team_num", *SCOREBOARD_FIELDS]:
        out[col] = out[col].astype("Int64")
    return out.sort_values("steamid").reset_index(drop=True)


def stats_from_events(kills: pd.DataFrame, damage: pd.DataFrame) -> pd.DataFrame:
    """Scoreboard stats per steamid from live-window kills and damage."""
    enemy = kills[kills["attacker_steamid"].notna() & ~kills["team_kill"] & ~kills["suicide"]]
    team_kills = kills[kills["team_kill"]]
    hits = damage[
        damage["attacker_steamid"].notna() & ~damage["team_damage"] & ~damage["self_damage"]
    ]
    parts = {
        "enemy_kills": enemy.groupby("attacker_steamid").size(),
        "team_kills": team_kills.groupby("attacker_steamid").size(),
        "deaths": kills.groupby("user_steamid").size(),
        "assists": kills[kills["assister_steamid"].notna()].groupby("assister_steamid").size(),
        "headshot_kills": enemy[enemy["headshot"]].groupby("attacker_steamid").size(),
        "damage": hits.groupby("attacker_steamid")["dmg_health_capped"].sum(),
        "utility_damage": hits[hits["is_utility"]]
        .groupby("attacker_steamid")["dmg_health_capped"]
        .sum(),
    }
    out = pd.DataFrame(parts).fillna(0).astype("int64")
    out["kills"] = out["enemy_kills"] - out["team_kills"]
    out.index = out.index.astype("string")
    out.index.name = "steamid"
    return out[list(STATS)]


def compare(game: pd.DataFrame, ours: pd.DataFrame) -> pd.DataFrame:
    """Long table: steamid, name, stat, ours, game, difference. One row per player per stat."""
    rows = []
    ours = ours.reindex(game["steamid"]).fillna(0).astype("int64")
    for player in game.itertuples(index=False):
        for stat, field in STATS.items():
            game_value = getattr(player, field)
            our_value = int(ours.loc[player.steamid, stat])
            rows.append(
                {
                    "steamid": player.steamid,
                    "name": player.name,
                    "stat": stat,
                    "ours": our_value,
                    "game": None if pd.isna(game_value) else int(game_value),
                    "difference": None if pd.isna(game_value) else our_value - int(game_value),
                }
            )
    return pd.DataFrame(rows)
