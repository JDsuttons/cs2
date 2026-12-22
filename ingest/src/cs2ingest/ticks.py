"""ticks.parquet: every live tick of every alive player, plus checks built from it.

Recipes from docs/data-capture.md ("ticks"). parse.compact_alive has already typed the
rows; here they are cut to the live window, given their round, and rounded: positions and
velocities to 0.1 units, angles to 0.01 degrees, as float32.
"""

import numpy as np
import pandas as pd

from cs2ingest.constants import GROUND_SPEED_SANITY_MAX
from cs2ingest.parse import AIM_PUNCH_COLUMNS, INPUT_FIELDS, TICK_FIELDS
from cs2ingest.rounds import TICK_RATE, RoundIndex

ROUND_TO_TENTH = ["X", "Y", "Z", "velocity_X", "velocity_Y", "velocity_Z"]
ROUND_TO_HUNDREDTH = [
    "yaw",
    "pitch",
    "usercmd_viewangle_x",
    "usercmd_viewangle_y",
    *AIM_PUNCH_COLUMNS,
]

TICK_COLUMNS = [
    "match_id",
    "round",
    "tick",
    "round_seconds",
    "steamid",
    "name",
    *(c for f in TICK_FIELDS for c in (AIM_PUNCH_COLUMNS if f == "aim_punch_angle" else [f])),
]


def build_ticks_table(
    alive: pd.DataFrame, index: RoundIndex, match_id: str
) -> tuple[pd.DataFrame, dict]:
    """Live-window rows with round columns, rounded. Also returns the speed check.

    `alive` is ParsedDemo.ticks. The speed check reads positions before they are rounded:
    rounding to 0.1 units moves a one-tick speed by up to 9 units/s.
    """
    tick = alive["tick"].to_numpy()
    inside = (tick >= index.window.start_tick) & (tick <= index.window.end_tick)
    t = alive[inside] if not inside.all() else alive
    t = t.reset_index(drop=True)
    located = index.locate(t["tick"])
    t["round"] = located["round"].to_numpy()
    t["round_seconds"] = located["round_seconds"].to_numpy()
    t["match_id"] = pd.Series([match_id] * len(t), dtype="string")
    check = ground_speed_check(t)
    for col in ROUND_TO_TENTH:
        t[col] = t[col].round(1).astype("float32")
    for col in ROUND_TO_HUNDREDTH:
        t[col] = t[col].round(2).astype("float32")
    return t[TICK_COLUMNS], check


def ground_speed(t: pd.DataFrame) -> pd.Series:
    """Horizontal speed from positions on consecutive ticks, units per second.

    Null where the player's previous tick is missing (first tick alive, a gap), is in an
    earlier round (respawn teleports), or either tick is airborne (jumps and falls).
    """
    player, _ = pd.factorize(t["steamid"])
    tick = t["tick"].to_numpy(dtype=np.int64)
    order = np.lexsort((tick, player))
    player, tick = player[order], tick[order]
    rnd = t["round"].to_numpy(dtype=np.float64, na_value=np.nan)[order]
    air = t["is_airborne"].astype("boolean").fillna(True).to_numpy(dtype=bool)[order]
    x = t["X"].to_numpy(dtype=np.float64)[order]
    y = t["Y"].to_numpy(dtype=np.float64)[order]
    valid = (
        (player[1:] == player[:-1])
        & (np.diff(tick) == 1)
        & (rnd[1:] == rnd[:-1])
        & ~air[1:]
        & ~air[:-1]
    )
    speed = np.full(len(t), np.nan)
    speed[1:] = np.where(valid, np.hypot(np.diff(x), np.diff(y)) * TICK_RATE, np.nan)
    out = np.empty(len(t))
    out[order] = speed
    return pd.Series(out, index=t.index)


def ground_speed_check(t: pd.DataFrame) -> dict:
    """Fastest ground speed in the match: a sanity check, logged but not enforced."""
    speed = ground_speed(t)
    if speed.notna().sum() == 0:
        return {"max_ground_speed": None, "limit": GROUND_SPEED_SANITY_MAX, "ticks_over": 0}
    at = speed.idxmax()
    return {
        "max_ground_speed": round(float(speed.max()), 1),
        "limit": GROUND_SPEED_SANITY_MAX,
        "ticks_over": int((speed > GROUND_SPEED_SANITY_MAX).sum()),
        "max_at_tick": int(t.at[at, "tick"]),
        "max_steamid": str(t.at[at, "steamid"]),
    }


def input_coverage(t: pd.DataFrame) -> dict:
    """Share of alive player-ticks with each input field present and non-zero."""
    n = len(t)
    fields = {
        col: {
            "non_null": round(float(t[col].notna().mean()), 4) if n else None,
            "non_zero": round(float((t[col].fillna(0) != 0).mean()), 4) if n else None,
        }
        for col in INPUT_FIELDS
    }
    return {"rows": n, "fields": fields}


def add_shooter_state(shots: pd.DataFrame, t: pd.DataFrame) -> pd.DataFrame:
    """The shooter's yaw, pitch and horizontal speed (from the game's velocity) on the
    shot's tick."""
    state = t[["tick", "steamid", "yaw", "pitch", "velocity_X", "velocity_Y"]]
    state = state.drop_duplicates(["tick", "steamid"]).rename(
        columns={"steamid": "user_steamid", "yaw": "user_yaw", "pitch": "user_pitch"}
    )
    speed = np.hypot(state["velocity_X"].astype("float64"), state["velocity_Y"].astype("float64"))
    state = state.assign(user_speed=speed.round(1).astype("float32")).drop(
        columns=["velocity_X", "velocity_Y"]
    )
    if shots.empty:
        return shots.assign(
            user_yaw=pd.Series(dtype="float32"),
            user_pitch=pd.Series(dtype="float32"),
            user_speed=pd.Series(dtype="float32"),
        )
    merged = shots.merge(state, on=["tick", "user_steamid"], how="left")
    merged.index = shots.index
    return merged
