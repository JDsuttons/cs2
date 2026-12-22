"""grenades.parquet (flight paths) and grenade_throws.parquet (one row per throw).

Recipe from docs/data-capture.md ("grenades"). `parse_grenades` gives one row per
grenade projectile per tick; only rows with a position are kept. Entity ids are reused
within a match, so a throw is a run of rows of one entity and one thrower with no gap
longer than MAX_PATH_GAP_TICKS.
"""

import numpy as np
import pandas as pd

from cs2ingest.rounds import RoundIndex

GRENADE_NAMES = {
    "CSmokeGrenadeProjectile": "smoke",
    "CHEGrenadeProjectile": "he",
    "CFlashbangProjectile": "flash",
    "CMolotovProjectile": "molotov",  # molotov and incendiary share the class
    "CDecoyProjectile": "decoy",
}
# The event that marks each grenade going off. Linked by entity id, except molotovs: the
# fire is a new entity, so inferno_startburn is linked by thrower and tick.
DETONATION_EVENTS = {
    "smoke": "smokegrenade_detonate",
    "he": "hegrenade_detonate",
    "flash": "flashbang_detonate",
    "decoy": "decoy_detonate",
    "molotov": "inferno_startburn",
}
# A flight's rows can skip a few ticks (up to 5 seen); an entity id is reused for a new
# throw after 64 ticks or more.
MAX_PATH_GAP_TICKS = 32
# A detonation may come up to this many ticks after the projectile's last row (seen: 1).
DETONATION_SLACK_TICKS = 2
# Positions closer than this (units) count as the same: the grenade has come to rest.
REST_TOLERANCE = 0.05

PATH_COLUMNS = [
    "match_id",
    "round",
    "tick",
    "round_seconds",
    "throw_id",
    "grenade",
    "grenade_type",
    "grenade_entity_id",
    "thrower_steamid",
    "thrower_name",
    "x",
    "y",
    "z",
]
THROW_COLUMNS = [
    "match_id",
    "round",
    "tick",
    "round_seconds",
    "throw_id",
    "grenade",
    "grenade_type",
    "grenade_entity_id",
    "thrower_steamid",
    "thrower_name",
    "throw_x",
    "throw_y",
    "throw_z",
    "land_tick",
    "land_x",
    "land_y",
    "land_z",
    "last_tick",
    "path_rows",
    "detonation",
    "detonation_tick",
    "detonation_x",
    "detonation_y",
    "detonation_z",
]


def build_grenade_tables(
    grenades: pd.DataFrame,
    events: dict[str, pd.DataFrame],
    index: RoundIndex,
    match_id: str,
) -> dict[str, pd.DataFrame]:
    paths = _paths(grenades, index, match_id)
    throws = _throws(paths, events, index, match_id)
    return {"grenades": paths[PATH_COLUMNS], "grenade_throws": throws[THROW_COLUMNS]}


def _paths(grenades: pd.DataFrame, index: RoundIndex, match_id: str) -> pd.DataFrame:
    g = grenades.rename(columns={"steamid": "thrower_steamid", "name": "thrower_name"})
    g = g.sort_values(["grenade_entity_id", "tick"], kind="stable").reset_index(drop=True)
    entity = g["grenade_entity_id"].to_numpy()
    thrower = g["thrower_steamid"].astype("string").fillna("").to_numpy(dtype=object)
    tick = g["tick"].to_numpy(dtype=np.int64)
    new_throw = np.ones(len(g), dtype=bool)
    new_throw[1:] = (
        (entity[1:] != entity[:-1])
        | (thrower[1:] != thrower[:-1])
        | (np.diff(tick) > MAX_PATH_GAP_TICKS)
    )
    g["_run"] = np.cumsum(new_throw)
    # Number throws by when they were thrown.
    first = g.groupby("_run")["tick"].transform("min")
    order = pd.DataFrame({"first": first, "run": g["_run"]}).drop_duplicates("run")
    order = order.sort_values(["first", "run"], kind="stable")
    ids = dict(zip(order["run"], range(1, len(order) + 1), strict=True))
    g["throw_id"] = g["_run"].map(ids).astype("int32")

    located = index.locate(g["tick"])
    g["round"] = located["round"]
    g["round_seconds"] = located["round_seconds"]
    g = g[g["round"].notna()]
    g = g.sort_values(["tick", "throw_id"], kind="stable").reset_index(drop=True)
    g["grenade_type"] = g["grenade_type"].astype("string")
    g["grenade"] = g["grenade_type"].map(lambda c: GRENADE_NAMES.get(c, str(c).lower()))
    g["grenade"] = g["grenade"].astype("string")
    g["thrower_steamid"] = g["thrower_steamid"].astype("string")
    g["thrower_name"] = g["thrower_name"].astype("string")
    for col in ("x", "y", "z"):
        g[col] = g[col].astype("float64").round(1).astype("float32")
    g.insert(0, "match_id", pd.Series([match_id] * len(g), dtype="string"))
    return g


def _throws(
    paths: pd.DataFrame, events: dict[str, pd.DataFrame], index: RoundIndex, match_id: str
) -> pd.DataFrame:
    if paths.empty:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in THROW_COLUMNS})
    p = paths.sort_values(["throw_id", "tick"], kind="stable")
    by = p.groupby("throw_id", sort=True)
    first = by.first()
    last = by.last()
    throws = pd.DataFrame(
        {
            "throw_id": first.index.to_numpy(),
            "grenade": first["grenade"].to_numpy(),
            "grenade_type": first["grenade_type"].to_numpy(),
            "grenade_entity_id": first["grenade_entity_id"].to_numpy(),
            "thrower_steamid": first["thrower_steamid"].to_numpy(),
            "thrower_name": first["thrower_name"].to_numpy(),
            "tick": first["tick"].to_numpy(),
            "throw_x": first["x"].to_numpy(),
            "throw_y": first["y"].to_numpy(),
            "throw_z": first["z"].to_numpy(),
            "last_tick": last["tick"].to_numpy(),
            "path_rows": by.size().to_numpy(),
        }
    )
    land = _landing(p)
    throws = throws.merge(land, on="throw_id", how="left")
    throws = throws.merge(_detonations(throws, events), on="throw_id", how="left")
    located = index.locate(throws["tick"])
    throws["round"] = located["round"]
    throws["round_seconds"] = located["round_seconds"]
    throws["detonation"] = throws["detonation"].astype("string")
    throws["detonation_tick"] = throws["detonation_tick"].astype("Int64")
    for col in ("detonation_x", "detonation_y", "detonation_z"):
        throws[col] = throws[col].astype("float64").round(1).astype("float32")
    throws.insert(0, "match_id", pd.Series([match_id] * len(throws), dtype="string"))
    return throws.sort_values(["tick", "throw_id"], kind="stable").reset_index(drop=True)


def _landing(p: pd.DataFrame) -> pd.DataFrame:
    """Where each grenade came to rest: the first row from which it stays at its final
    position. A grenade still moving on its last row (a flash going off in the air) lands
    on that row."""
    final = p.groupby("throw_id")[["x", "y", "z"]].transform("last")
    moved = (
        (p[["x", "y", "z"]].astype("float64") - final.astype("float64")).abs() > REST_TOLERANCE
    ).any(axis=1)
    # Position in the throw (0-based), and of the last row that was away from the final spot.
    pos = p.groupby("throw_id").cumcount()
    last_moved = pos.where(moved).groupby(p["throw_id"]).max()
    size = p.groupby("throw_id").size()
    land_pos = (last_moved + 1).fillna(0).astype(int).clip(upper=size - 1)
    rows = p.assign(_pos=pos.to_numpy())
    rows = rows.merge(land_pos.rename("_land").reset_index(), on="throw_id")
    rows = rows[rows["_pos"] == rows["_land"]]
    return rows[["throw_id", "tick", "x", "y", "z"]].rename(
        columns={"tick": "land_tick", "x": "land_x", "y": "land_y", "z": "land_z"}
    )


def _detonations(throws: pd.DataFrame, events: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """The first detonation event of the right kind linked to each throw."""
    found = []
    for grenade, event in DETONATION_EVENTS.items():
        ev = events.get(event)
        mine = throws[throws["grenade"] == grenade]
        if ev is None or ev.empty or mine.empty:
            continue
        ev = ev.rename(
            columns={
                "tick": "detonation_tick",
                "x": "detonation_x",
                "y": "detonation_y",
                "z": "detonation_z",
            }
        )
        cols = ["throw_id", "tick", "last_tick"]
        if grenade == "molotov":
            ev = ev.assign(thrower_steamid=ev["user_steamid"].astype("string"))
            pairs = mine[[*cols, "thrower_steamid"]].merge(ev, on="thrower_steamid")
            ok = pairs["detonation_tick"] >= pairs["last_tick"]
        else:
            pairs = mine[[*cols, "grenade_entity_id"]].merge(
                ev, left_on="grenade_entity_id", right_on="entityid"
            )
            ok = pairs["detonation_tick"] >= pairs["tick"]
        ok &= pairs["detonation_tick"] <= pairs["last_tick"] + DETONATION_SLACK_TICKS
        pairs = pairs[ok].sort_values(["throw_id", "detonation_tick"]).drop_duplicates("throw_id")
        found.append(
            pairs[
                ["throw_id", "detonation_tick", "detonation_x", "detonation_y", "detonation_z"]
            ].assign(detonation=event)
        )
    if not found:
        return pd.DataFrame(
            columns=[
                "throw_id",
                "detonation",
                "detonation_tick",
                "detonation_x",
                "detonation_y",
                "detonation_z",
            ]
        )
    return pd.concat(found, ignore_index=True)
