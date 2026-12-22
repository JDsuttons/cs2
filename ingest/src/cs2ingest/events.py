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

# Utility damage: fire, and HE explosions. A grenade that hits a player in flight deals
# 1 damage under its own weapon name; the game counts that in damage_total but not in
# utility_damage_total. An HE's explosion damage lands on its hegrenade_detonate tick, so
# an HE hit on any other tick is an impact. molotov and incgrenade hits are always
# impacts: their fire hurts as "inferno".
FIRE_WEAPONS = frozenset({"inferno"})
HE_WEAPON = "hegrenade"
GRENADE_WEAPONS = frozenset(
    {"hegrenade", "molotov", "incgrenade", "flashbang", "smokegrenade", "decoy"}
)
# Weapons whose damage can come after the thrower died.
BOT_SAFE_WEAPONS = GRENADE_WEAPONS | FIRE_WEAPONS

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


# The most health a player can have: the cap for a killing hit when nothing else is known.
MAX_HEALTH = 100


def capped_damage(damage: pd.DataFrame, ticks: pd.DataFrame) -> pd.Series:
    """`dmg_health` limited to the health the victim had left.

    `damage` needs `round` and the event's `health` (after the hit), in the parser's event
    order within a tick. A hit that leaves the victim alive cannot overkill, so it counts
    in full. A killing hit is limited to the victim's `health` on the tick before, with
    hits on one victim in the same tick sharing what is left. When the tick data has no
    living victim (a player the parser cannot name, or a player whose own pawn is dead
    because they are controlling a bot), it is limited to the victim's health after their
    previous hit that round, or failing that to MAX_HEALTH. Victims with neither Steam ID
    nor name are bots that replaced a disconnected player, absent from the tick data:
    within a round they are taken as one player.
    """
    if damage.empty:
        return pd.Series(dtype="Int64", index=damage.index)
    health = (
        ticks[["tick", "steamid", "health"]]
        .dropna()
        .drop_duplicates(["tick", "steamid"])
        .rename(columns={"tick": "_before", "steamid": "user_steamid", "health": "_health"})
    )
    keyed = damage[["tick", "user_steamid", "dmg_health"]].copy()
    keyed["_before"] = keyed["tick"] - 1
    keyed["_row"] = np.arange(len(keyed))
    merged = keyed.merge(health, on=["_before", "user_steamid"], how="left").sort_values("_row")
    dmg = merged["dmg_health"].to_numpy(dtype=np.int64)
    start = merged["_health"].to_numpy(dtype=np.float64)
    # Damage already dealt to the same victim earlier in the same tick.
    earlier = (
        merged.assign(_dmg=dmg)
        .groupby(["tick", "user_steamid"], dropna=False, sort=False)["_dmg"]
        .cumsum()
        .to_numpy()
        - dmg
    )
    # Applying hits one by one leaves max(health - earlier raw damage, 0) for the next hit.
    from_ticks = np.minimum(dmg, np.maximum(np.nan_to_num(start) - earlier, 0))

    after = damage["health"].astype("Float64").to_numpy(dtype=np.float64, na_value=np.nan)
    victim = damage["user_steamid"].astype("string")
    if "user_name" in damage:
        victim = victim.fillna("name:" + damage["user_name"].astype("string"))
    victim = victim.fillna("unnamed")
    previous = (
        pd.Series(after, index=damage.index)
        .groupby([victim, damage["round"]], dropna=False, sort=False)
        .shift(1)
        .to_numpy(dtype=np.float64, copy=True)
    )
    from_previous = np.minimum(dmg, np.where(previous > 0, previous, MAX_HEALTH))

    kills = ~(after > 0)  # a missing health counts as a kill: capped, never inflated
    living = start > 0
    capped = np.where(~kills, dmg, np.where(living, from_ticks, from_previous))
    return pd.Series(capped.astype(np.int64), index=damage.index, dtype="Int64")


def grenade_impacts(damage: pd.DataFrame, he_detonations: pd.DataFrame | None) -> pd.Series:
    """Hits by a grenade in flight rather than by its explosion or fire."""
    weapon = damage["weapon"].astype("string")
    exploded = pd.Series(False, index=damage.index)
    if he_detonations is not None and not he_detonations.empty:
        keys = set(
            zip(
                he_detonations["tick"].astype("int64"),
                he_detonations["user_steamid"].astype("string"),
                strict=True,
            )
        )
        pairs = zip(damage["tick"].astype("int64"), damage["attacker_steamid"], strict=True)
        exploded = pd.Series([(t, a) in keys for t, a in pairs], index=damage.index)
    impact = weapon.isin(GRENADE_WEAPONS).fillna(False) & ~((weapon == HE_WEAPON) & exploded)
    return impact.astype(bool)


def _damage(df: pd.DataFrame, ticks: pd.DataFrame, events: dict[str, pd.DataFrame]) -> pd.DataFrame:
    df["dmg_health_capped"] = capped_damage(df, ticks)
    df["is_grenade_impact"] = grenade_impacts(df, events.get("hegrenade_detonate"))
    weapon = df["weapon"].astype("string")
    is_explosion_or_fire = (weapon == HE_WEAPON) | weapon.isin(FIRE_WEAPONS)
    df["is_utility"] = (is_explosion_or_fire.fillna(False) & ~df["is_grenade_impact"]).astype(bool)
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
    ticks: pd.DataFrame,
    rounds: pd.DataFrame,
    index: RoundIndex,
    match_id: str,
) -> dict[str, pd.DataFrame]:
    tables = {}
    for table, sources in EVENT_TABLES.items():
        df = _normalise(_concat(events, sources, with_kind=len(sources) > 1))
        located = index.locate(df["tick"])
        df = df.assign(round=located["round"], round_seconds=located["round_seconds"])
        if table == "damage" and not df.empty:
            # Capped before the window filter, from the full event order.
            df = _damage(df, ticks, events)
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
    deaths = live_deaths(tables["kills"])
    for table, roles in BOT_CONTROL_ROLES.items():
        df = tables[table]
        for role in roles:
            df[f"{role}_controls_bot"] = controls_bot(df, role, deaths)
    return tables


# Bot takeover: after dying, a player can take control of a bot teammate. Events then
# carry the player's own Steam ID, but the scoreboard does not credit them with what the
# bot does, or with the bot's death. Flagged on these tables and roles.
BOT_CONTROL_ROLES = {
    "kills": ["attacker", "user"],
    "damage": ["attacker", "user"],
    "shots": ["user"],
}


def live_deaths(kills: pd.DataFrame) -> dict[tuple[str, int], list[int]]:
    """Each player's death ticks per round, after freeze end. A death in freeze time (a
    `world` death during a pause, say) is followed by a respawn, not a bot."""
    if kills.empty or "user_steamid" not in kills:
        return {}
    live = kills[kills["user_steamid"].notna() & (kills["round_seconds"] >= 0).fillna(False)]
    grouped = live.groupby(["user_steamid", "round"])["tick"]
    return {(str(s), int(r)): sorted(int(t) for t in ts) for (s, r), ts in grouped}


def controls_bot(
    df: pd.DataFrame, role: str, deaths: dict[tuple[str, int], list[int]]
) -> pd.Series:
    """The role's player is controlling a bot: the event is after their first live death in
    the round and at or before their second. With no second death, only gun and knife
    events count: a dead player's grenade still burns and explodes as their own."""
    column = f"{role}_steamid"
    if df.empty or column not in df:
        return pd.Series(False, index=df.index, dtype=bool)
    weapons = (
        df["weapon"].astype("string").str.removeprefix("weapon_")
        if "weapon" in df
        else pd.Series(pd.NA, index=df.index, dtype="string")
    )
    flags = []
    for steamid, rnd, tick, weapon in zip(
        df[column], df["round"], df["tick"], weapons, strict=True
    ):
        ticks = deaths.get((str(steamid), int(rnd))) if not pd.isna(steamid) else None
        if not ticks or tick <= ticks[0]:
            flags.append(False)
        elif len(ticks) > 1:
            flags.append(tick <= ticks[1])
        else:
            flags.append(pd.isna(weapon) or weapon not in BOT_SAFE_WEAPONS)
    return pd.Series(flags, index=df.index, dtype=bool)


def raw_event_counts(events: dict[str, pd.DataFrame]) -> dict[str, int]:
    """Rows per event table before the live-window filter."""
    return {
        table: sum(len(events[name]) for name in sources if name in events)
        for table, sources in EVENT_TABLES.items()
    }
