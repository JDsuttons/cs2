"""Event tables: kills, damage, shots, blinds, utility, bomb, items.

Recipes from docs/data-capture.md ("Event tables", "Recipes"). Every table keeps all the
parser's columns except the ones in DROPPED_COLUMNS, gains the common columns
(`match_id`, `round`, `tick`, `round_seconds`) and keeps live-window rows only.
"""

import numpy as np
import pandas as pd

from cs2ingest.parse import (
    BLIND_EVENTS,
    BOMB_EVENTS,
    DAMAGE_EVENTS,
    ITEM_EVENTS,
    KILL_EVENTS,
    SHOT_EVENTS,
    UTILITY_EVENTS,
)
from cs2ingest.rounds import RoundIndex

# Event table name to its source events. Tables with several sources get a `kind` column.
EVENT_TABLES = {
    "kills": KILL_EVENTS,
    "damage": DAMAGE_EVENTS,
    "shots": SHOT_EVENTS,
    "blinds": BLIND_EVENTS,
    "utility": UTILITY_EVENTS,
    "bomb": BOMB_EVENTS,
    "items": ITEM_EVENTS,
}

# Weapons whose damage counts as utility damage.
UTILITY_WEAPONS = frozenset({"hegrenade", "inferno", "molotov"})

DROPPED_COLUMNS = frozenset(
    {
        "total_rounds_played",  # replaced by `round`
        # Skins and item ownership are not captured (CLAUDE.md, data rules).
        "weapon_itemid",
        "weapon_fauxitemid",
        "weapon_originalowner_xuid",
        "ispainted",
    }
)

COMMON_COLUMNS = ["match_id", "round", "tick", "round_seconds"]


def _concat(events: dict[str, pd.DataFrame], names: list[str], with_kind: bool) -> pd.DataFrame:
    frames = []
    for name in names:
        df = events.get(name)
        if df is None or df.empty:
            continue
        df = df.copy()
        df["_order"] = np.arange(len(df))  # the parser's order within an event
        if with_kind:
            df.insert(0, "kind", name)
        frames.append(df)
    if not frames:
        return pd.DataFrame({"tick": pd.Series(dtype="int64")})
    out = pd.concat(frames, ignore_index=True)
    sort = ["tick", "_order"] if not with_kind else ["tick", "kind", "_order"]
    return out.sort_values(sort, kind="stable").drop(columns="_order").reset_index(drop=True)


def _normalise(df: pd.DataFrame) -> pd.DataFrame:
    df = df.drop(columns=[c for c in df.columns if c in DROPPED_COLUMNS])
    for col in df.columns:
        if col.endswith("steamid"):
            ids = df[col].astype("string")
            df[col] = ids.mask(ids.isin(["", "0", "nan", "None"]))
        elif col.endswith("team_num"):
            df[col] = df[col].astype("Int64")
        elif col.endswith(("_name", "_last_place_name")) or col in ("weapon", "hitgroup", "item"):
            df[col] = df[col].astype("string")
    return df


def _eq(a: pd.Series, b: pd.Series) -> pd.Series:
    """Element-wise equality with missing values counting as not equal."""
    return (a == b).fillna(False).astype(bool)


def _same_team(df: pd.DataFrame) -> pd.Series:
    """Attacker and victim are different players on the same team."""
    attacker = df["attacker_steamid"]
    return (
        attacker.notna()
        & _eq(df["attacker_team_num"], df["user_team_num"])
        & ~_eq(attacker, df["user_steamid"])
    )


def _self(df: pd.DataFrame) -> pd.Series:
    return _eq(df["attacker_steamid"], df["user_steamid"])


def _kills(df: pd.DataFrame) -> pd.DataFrame:
    df["team_kill"] = _same_team(df)
    df["suicide"] = _self(df)
    return df


def _blinds(df: pd.DataFrame) -> pd.DataFrame:
    df["team_flash"] = _same_team(df)
    df["self_flash"] = _self(df)
    return df


def capped_damage(damage: pd.DataFrame, sampled_ticks: pd.DataFrame) -> pd.Series:
    """`dmg_health` limited to the health the victim had left.

    The victim's health is read on the tick before the hit. Hits on one victim in the
    same tick are applied in event order and share what is left. Rows must be in the
    parser's event order within a tick.
    """
    if damage.empty:
        return pd.Series(dtype="Int64", index=damage.index)
    health = (
        sampled_ticks[["tick", "steamid", "health"]]
        .dropna()
        .drop_duplicates(["tick", "steamid"])
        .rename(columns={"tick": "_before", "steamid": "user_steamid", "health": "_health"})
    )
    keyed = damage[["tick", "user_steamid", "dmg_health"]].copy()
    keyed["_before"] = keyed["tick"] - 1
    keyed["_row"] = np.arange(len(keyed))
    merged = keyed.merge(health, on=["_before", "user_steamid"], how="left").sort_values("_row")
    dmg = merged["dmg_health"].to_numpy(dtype=np.int64)
    # Without a recorded health (should not happen) fall back to the raw damage.
    start = merged["_health"].to_numpy(dtype=np.float64)
    start = np.where(np.isnan(start), dmg, start)
    # Damage already dealt to the same victim earlier in the same tick.
    earlier = (
        merged.assign(_dmg=dmg)
        .groupby(["tick", "user_steamid"], dropna=False, sort=False)["_dmg"]
        .cumsum()
        .to_numpy()
        - dmg
    )
    # Applying hits one by one leaves max(health - earlier raw damage, 0) for the next hit:
    # once health reaches 0 every later hit in the tick gets 0.
    remaining = np.maximum(start - earlier, 0)
    capped = np.minimum(dmg, remaining).astype(np.int64)
    return pd.Series(capped, index=damage.index, dtype="Int64")


def _damage(df: pd.DataFrame, sampled_ticks: pd.DataFrame) -> pd.DataFrame:
    df["dmg_health_capped"] = capped_damage(df, sampled_ticks)
    df["is_utility"] = df["weapon"].isin(UTILITY_WEAPONS).fillna(False).astype(bool)
    df["team_damage"] = _same_team(df)
    df["self_damage"] = _self(df)
    return df


def _site_letter(place: pd.Series) -> pd.Series:
    letters = place.astype("string").str.extract(r"^Bombsite([AB])$", expand=False)
    return letters.astype("string")


def _bomb(df: pd.DataFrame, rounds: pd.DataFrame) -> pd.DataFrame:
    if "site" in df:
        df = df.rename(columns={"site": "site_entity"})  # an entity id, not a letter
    plants = df["kind"].isin(["bomb_beginplant", "bomb_planted"])
    site = pd.Series(pd.NA, index=df.index, dtype="string")
    site[plants] = _site_letter(df.loc[plants, "user_last_place_name"])
    # Defuses and explosions take the site of the round's plant.
    after = df["kind"].isin(["bomb_begindefuse", "bomb_defused", "bomb_exploded"])
    round_site = df["round"].map(rounds.set_index("round")["bomb_site"])
    site[after] = round_site[after].astype("string")
    df["site"] = site
    return df


def build_event_tables(
    events: dict[str, pd.DataFrame],
    sampled_ticks: pd.DataFrame,
    rounds: pd.DataFrame,
    index: RoundIndex,
    match_id: str,
) -> dict[str, pd.DataFrame]:
    tables = {}
    for table, sources in EVENT_TABLES.items():
        df = _normalise(_concat(events, sources, with_kind=len(sources) > 1))
        if table == "damage":
            # Capped before the window filter, from the full event order.
            df = _damage(df, sampled_ticks) if not df.empty else df
        located = index.locate(df["tick"])
        df = df.assign(round=located["round"], round_seconds=located["round_seconds"])
        df = df[df["round"].notna()].reset_index(drop=True)
        if not df.empty:
            if table == "kills":
                df = _kills(df)
            elif table == "blinds":
                df = _blinds(df)
            elif table == "bomb":
                df = _bomb(df, rounds)
        df.insert(0, "match_id", pd.Series([match_id] * len(df), dtype="string"))
        rest = [c for c in df.columns if c not in COMMON_COLUMNS]
        tables[table] = df[COMMON_COLUMNS + rest]
    return tables


def raw_event_counts(events: dict[str, pd.DataFrame]) -> dict[str, int]:
    """Rows per event table before the live-window filter."""
    return {
        table: sum(len(events[name]) for name in sources if name in events)
        for table, sources in EVENT_TABLES.items()
    }
