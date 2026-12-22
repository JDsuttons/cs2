"""economy.parquet: each player's money and kit at freeze end and at round end.

Recipe from docs/data-capture.md ("economy"). `buy_type` is the team's, from its total
equipment value at freeze end, with thresholds in cs2ingest.constants.
"""

import pandas as pd

from cs2ingest.constants import ECO_MAX_TEAM_EQUIP_VALUE, FULL_BUY_MIN_TEAM_EQUIP_VALUE
from cs2ingest.rounds import TEAM_NUM_SIDE

PHASES = {"freeze_end": "freeze_end_tick", "round_end": "end_tick"}
SNAPSHOT_COLUMNS = [
    "balance",
    "start_balance",
    "cash_spent_this_round",
    "current_equip_value",
    "round_start_equip_value",
    "armor_value",
    "has_helmet",
    "has_defuser",
    "ping",
]
ECONOMY_COLUMNS = [
    "match_id",
    "round",
    "phase",
    "tick",
    "steamid",
    "name",
    "team_num",
    "side",
    *SNAPSHOT_COLUMNS,
    "inventory",
    "team_equip_value",
    "buy_type",
]


def buy_type(team_equip_value: int) -> str:
    if team_equip_value < ECO_MAX_TEAM_EQUIP_VALUE:
        return "eco"
    if team_equip_value >= FULL_BUY_MIN_TEAM_EQUIP_VALUE:
        return "full"
    return "force"


def build_economy(
    ticks: pd.DataFrame, snapshots: pd.DataFrame, rounds: pd.DataFrame, match_id: str
) -> pd.DataFrame:
    frames = []
    for phase, column in PHASES.items():
        at = rounds[["round", column]].dropna().rename(columns={column: "tick"})
        at["tick"] = at["tick"].astype("int64")
        at["phase"] = phase
        frames.append(at)
    wanted = pd.concat(frames, ignore_index=True)

    players = ticks[ticks["tick"].isin(wanted["tick"]) & ticks["team_num"].isin(TEAM_NUM_SIDE)]
    players = players[["tick", "steamid", "name", "team_num", *SNAPSHOT_COLUMNS]].copy()
    players["tick"] = players["tick"].astype("int64")
    eco = wanted.merge(players, on="tick", how="inner")
    inventory = snapshots[["tick", "steamid", "inventory"]].drop_duplicates(["tick", "steamid"])
    inventory = inventory.assign(tick=inventory["tick"].astype("int64"))
    eco = eco.merge(inventory, on=["tick", "steamid"], how="left")

    eco["team_num"] = eco["team_num"].astype("int8")
    eco["side"] = eco["team_num"].map(TEAM_NUM_SIDE).astype("string")
    # The round's buy: each team's equipment value at freeze end, on both phases' rows.
    freeze = eco[eco["phase"] == "freeze_end"]
    team_value = freeze.groupby(["round", "team_num"])["current_equip_value"].sum()
    eco = eco.merge(
        team_value.rename("team_equip_value").reset_index(), on=["round", "team_num"], how="left"
    )
    eco["team_equip_value"] = eco["team_equip_value"].astype("Int64")
    eco["buy_type"] = (
        eco["team_equip_value"]
        .map(lambda v: buy_type(int(v)) if pd.notna(v) else None)
        .astype("string")
    )
    eco["phase"] = eco["phase"].astype("string")
    eco["steamid"] = eco["steamid"].astype("string")
    eco["name"] = eco["name"].astype("string")
    eco.insert(0, "match_id", pd.Series([match_id] * len(eco), dtype="string"))
    eco = eco.sort_values(["round", "phase", "team_num", "steamid"], kind="stable")
    # freeze_end sorts before round_end, as it happens.
    return eco[ECONOMY_COLUMNS].reset_index(drop=True)
