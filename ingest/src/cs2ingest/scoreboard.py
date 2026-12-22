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


def game_scoreboard(ticks: pd.DataFrame, rounds: pd.DataFrame) -> pd.DataFrame:
    """One row per player on T or CT at the last live round_end, with the game's totals."""
    last_end = int(rounds["end_tick"].iloc[-1])
    at = ticks[(ticks["tick"] == last_end) & ticks["team_num"].isin([2, 3])]
    out = at[["steamid", "name", "team_num", *SCOREBOARD_FIELDS]].copy()
    out["steamid"] = out["steamid"].astype("string")
    out["name"] = out["name"].astype("string")
    out.insert(0, "tick", last_end)
    for col in ["team_num", *SCOREBOARD_FIELDS]:
        out[col] = out[col].astype("Int64")
    return out.sort_values("steamid").reset_index(drop=True)


# Columns the stats read. An event table with no rows can lack them.
KILL_COLUMNS = {
    "tick": "int64",
    "weapon": "string",
    "attacker_steamid": "string",
    "user_steamid": "string",
    "assister_steamid": "string",
    "user_team_num": "Int64",
    "assister_team_num": "Int64",
    "team_kill": "bool",
    "suicide": "bool",
    "headshot": "bool",
    "attacker_controls_bot": "bool",
    "user_controls_bot": "bool",
}
DAMAGE_COLUMNS = {
    "tick": "int64",
    "attacker_steamid": "string",
    "team_damage": "bool",
    "self_damage": "bool",
    "is_utility": "bool",
    "attacker_controls_bot": "bool",
    "dmg_health_capped": "Int64",
}
# Deaths the scoreboard does not count (docs/data-capture.md, "Recipes").
UNCOUNTED_DEATH_WEAPONS = frozenset({"planted_c4"})


def _with_columns(df: pd.DataFrame, columns: dict[str, str]) -> pd.DataFrame:
    missing = {c: pd.Series(dtype=t, index=df.index) for c, t in columns.items() if c not in df}
    return df.assign(**missing) if missing else df


def _eq(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a == b).fillna(False).astype(bool)


def stats_from_events(
    kills: pd.DataFrame, damage: pd.DataFrame, until_tick: int | None = None
) -> pd.DataFrame:
    """Scoreboard stats per steamid from live-window kills and damage.

    Recipes from docs/data-capture.md ("Recipes"). `until_tick` is the scoreboard's tick:
    events after it (a death after the last round_end) are not on it yet.
    """
    kills = _with_columns(kills, KILL_COLUMNS)
    damage = _with_columns(damage, DAMAGE_COLUMNS)
    if until_tick is not None:
        kills = kills[kills["tick"] <= until_tick]
        damage = damage[damage["tick"] <= until_tick]
    by_player = ~kills["attacker_controls_bot"].fillna(False).astype(bool)
    enemy = kills[
        kills["attacker_steamid"].notna() & ~kills["team_kill"] & ~kills["suicide"] & by_player
    ]
    deaths = kills[
        ~kills["user_controls_bot"].fillna(False).astype(bool)
        & ~kills["weapon"].isin(UNCOUNTED_DEATH_WEAPONS).fillna(False).astype(bool)
    ]
    assists = kills[
        kills["assister_steamid"].notna() & ~_eq(kills["assister_team_num"], kills["user_team_num"])
    ]
    hits = damage[
        damage["attacker_steamid"].notna()
        & ~damage["team_damage"]
        & ~damage["self_damage"]
        & ~damage["attacker_controls_bot"].fillna(False).astype(bool)
    ]
    parts = {
        "kills": enemy.groupby("attacker_steamid").size(),
        "deaths": deaths.groupby("user_steamid").size(),
        "assists": assists.groupby("assister_steamid").size(),
        "headshot_kills": enemy[enemy["headshot"]].groupby("attacker_steamid").size(),
        "damage": hits.groupby("attacker_steamid")["dmg_health_capped"].sum(),
        "utility_damage": hits[hits["is_utility"]]
        .groupby("attacker_steamid")["dmg_health_capped"]
        .sum(),
    }
    out = pd.DataFrame(parts).reindex(columns=list(STATS)).fillna(0).astype("int64")
    out.index = out.index.astype("string")
    out.index.name = "steamid"
    return out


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
