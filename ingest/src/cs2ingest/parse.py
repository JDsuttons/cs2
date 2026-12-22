"""The only module that calls the demo parser.

A demo gets one `parse_events` call for all events, one `parse_grenades` call, and tick
data from `parse_ticks` (decision 12):

- Every tick of the live window, read in equal chunks of at most MAX_CHUNK_TICKS. Each
  call costs about 2 s however few ticks it reads, and its peak memory grows with the
  ticks it reads (about 15 MB per 1,000), so one call over a 36-round match peaked above
  4 GB. Each chunk is cut down at once to the alive players' TICK_FIELDS, with compact
  types, plus every player's KEY_FIELDS at the key ticks (round boundaries and the tick
  before each hit).
- `inventory` at the round snapshot ticks only, in a call of its own: a list per player
  per tick is too heavy to read on every tick, and the call takes a fraction of a second.

Everything downstream works on the plain tables in `ParsedDemo`, so it can be tested
without a demo.
"""

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

from cs2ingest.rounds import live_window

ROUND_EVENTS = [
    "begin_new_match",
    "round_start",
    "round_freeze_end",
    "round_end",
    "round_officially_ended",
    "cs_win_panel_match",
]
KILL_EVENTS = ["player_death"]
DAMAGE_EVENTS = ["player_hurt"]
SHOT_EVENTS = ["weapon_fire"]
BLIND_EVENTS = ["player_blind"]
UTILITY_EVENTS = [
    "smokegrenade_detonate",
    "smokegrenade_expired",
    "flashbang_detonate",
    "hegrenade_detonate",
    "inferno_startburn",
    "inferno_expire",
    "decoy_detonate",
]
BOMB_EVENTS = [
    "bomb_beginplant",
    "bomb_planted",
    "bomb_begindefuse",
    "bomb_defused",
    "bomb_exploded",
    "bomb_dropped",
    "bomb_pickup",
]
ITEM_EVENTS = ["item_pickup", "item_equip", "weapon_reload", "weapon_zoom", "player_jump"]

EVENTS = [
    *ROUND_EVENTS,
    *KILL_EVENTS,
    *DAMAGE_EVENTS,
    *SHOT_EVENTS,
    *BLIND_EVENTS,
    *UTILITY_EVENTS,
    *BOMB_EVENTS,
    *ITEM_EVENTS,
]
# Extra columns on every event, per player in it (`user_`, `attacker_`, ...) and per event.
EVENT_PLAYER_FIELDS = ["X", "Y", "Z", "team_num", "last_place_name"]
EVENT_OTHER_FIELDS = ["total_rounds_played"]

# ticks.parquet, in the order of docs/data-capture.md ("ticks").
TICK_FIELDS = [
    # Position and movement
    "X",
    "Y",
    "Z",
    "yaw",
    "pitch",
    "velocity_X",
    "velocity_Y",
    "velocity_Z",
    "is_airborne",
    "is_walking",
    "ducking",
    "duck_amount",
    "move_type",
    "last_place_name",
    # State
    "health",
    "armor_value",
    "has_helmet",
    "has_defuser",
    "is_alive",
    "team_num",
    "flash_duration",
    "is_defusing",
    "in_bomb_zone",
    "in_buy_zone",
    # Weapon and aim
    "active_weapon_name",
    "active_weapon_ammo",
    "total_ammo_left",
    "is_in_reload",
    "shots_fired",
    "accuracy_penalty",
    "aim_punch_angle",
    "is_scoped",
    "zoom_lvl",
    # Input
    "usercmd_mouse_dx",
    "usercmd_mouse_dy",
    "usercmd_viewangle_x",
    "usercmd_viewangle_y",
    # Visibility
    "approximate_spotted_by",
    "spotted",
    # Money
    "balance",
    "current_equip_value",
]
INPUT_FIELDS = [
    "usercmd_mouse_dx",
    "usercmd_mouse_dy",
    "usercmd_viewangle_x",
    "usercmd_viewangle_y",
]

# The game's own scoreboard: the ground truth for every stat built from events.
SCOREBOARD_FIELDS = [
    "kills_total",
    "deaths_total",
    "assists_total",
    "headshot_kills_total",
    "damage_total",
    "utility_damage_total",
]
# Read on every tick but only kept, for every player alive or not, at the key ticks:
# sides and score for rounds, health for capped damage, the scoreboard, and economy.
TEAM_FIELDS = ["team_clan_name", "team_rounds_total"]
ECONOMY_FIELDS = ["start_balance", "cash_spent_this_round", "round_start_equip_value", "ping"]
KEY_FIELDS = [
    "team_num",
    "is_alive",
    "health",
    "armor_value",
    "has_helmet",
    "has_defuser",
    "balance",
    "current_equip_value",
    *TEAM_FIELDS,
    *SCOREBOARD_FIELDS,
    *ECONOMY_FIELDS,
]
PARSED_TICK_FIELDS = [*TICK_FIELDS, *(f for f in KEY_FIELDS if f not in TICK_FIELDS)]
MAX_CHUNK_TICKS = 50_000

# Compact types for the alive ticks. Integers are nullable: some demos leave gaps.
INT_TYPES = {
    "move_type": "Int8",
    "health": "Int16",
    "armor_value": "Int16",
    "team_num": "Int8",
    "active_weapon_ammo": "Int16",
    "total_ammo_left": "Int16",
    "shots_fired": "Int16",
    "zoom_lvl": "Int8",
    "usercmd_mouse_dx": "Int32",
    "usercmd_mouse_dy": "Int32",
    "balance": "Int32",
    "current_equip_value": "Int32",
}
FLOAT_FIELDS = [
    "X",
    "Y",
    "Z",
    "yaw",
    "pitch",
    "velocity_X",
    "velocity_Y",
    "velocity_Z",
    "duck_amount",
    "flash_duration",
    "accuracy_penalty",
    "usercmd_viewangle_x",
    "usercmd_viewangle_y",
]
BOOL_FIELDS = [
    "is_airborne",
    "is_walking",
    "ducking",
    "has_helmet",
    "has_defuser",
    "is_alive",
    "is_defusing",
    "in_bomb_zone",
    "in_buy_zone",
    "is_in_reload",
    "is_scoped",
    "spotted",
]
TEXT_FIELDS = ["last_place_name", "active_weapon_name"]
# aim_punch_angle is a (pitch, yaw, roll) list; kept as three columns.
AIM_PUNCH_COLUMNS = ["aim_punch_x", "aim_punch_y", "aim_punch_z"]

# Read at the snapshot ticks only (see the module docstring).
SNAPSHOT_FIELDS = ["inventory"]
SNAPSHOT_EVENTS = ["round_freeze_end", "round_end"]

GRENADE_COLUMNS = ["grenade_type", "grenade_entity_id", "x", "y", "z", "tick", "steamid", "name"]


@dataclass
class ParsedDemo:
    header: dict[str, str]
    # Event name to table. An event that never fired is absent.
    events: dict[str, pd.DataFrame]
    # Alive players on every tick from the one before the live window to its end, in tick
    # order: tick, steamid (text), name, TICK_FIELDS as compact_alive leaves them.
    ticks: pd.DataFrame
    # Every player (alive or not) at the key ticks: tick, steamid (text), name, KEY_FIELDS.
    key_ticks: pd.DataFrame
    # One row per player per snapshot tick: tick, steamid (text), name, inventory.
    snapshots: pd.DataFrame
    # parse_grenades rows that have a position: GRENADE_COLUMNS, steamid as text.
    grenades: pd.DataFrame


class DemoParseError(Exception):
    pass


def _event_ticks(events: dict[str, pd.DataFrame], names: list[str]) -> set[int]:
    return {int(t) for name in names if name in events for t in events[name]["tick"]}


def snapshot_tick_list(events: dict[str, pd.DataFrame], start: int, end: int) -> list[int]:
    return sorted(t for t in _event_ticks(events, SNAPSHOT_EVENTS) if start <= t <= end)


def key_tick_list(events: dict[str, pd.DataFrame]) -> list[int]:
    """Round boundaries, and the tick before each player_hurt (health for capped damage)."""
    ticks = _event_ticks(events, SNAPSHOT_EVENTS)
    ticks.update(t - 1 for t in _event_ticks(events, ["player_hurt"]) if t > 0)
    return sorted(ticks)


def tick_chunks(first: int, last: int, max_ticks: int = MAX_CHUNK_TICKS) -> list[range]:
    """first..last inclusive, in the fewest equal chunks of at most max_ticks."""
    total = last - first + 1
    if total <= 0:
        return []
    count = math.ceil(total / max_ticks)
    edges = [first + round(i * total / count) for i in range(count + 1)]
    return [range(a, b) for a, b in zip(edges[:-1], edges[1:], strict=True)]


def compact_alive(raw: pd.DataFrame) -> pd.DataFrame:
    """Alive players' TICK_FIELDS from a parse_ticks table, with compact types.

    Floats become float32, integers small nullable types, Steam IDs text (also inside
    approximate_spotted_by), and aim_punch_angle three columns. Not rounded: ticks.py
    rounds after reading speeds from the exact positions.
    """
    alive = raw["is_alive"].astype("boolean").fillna(False).to_numpy(dtype=bool)
    t = raw.loc[alive, ["tick", "steamid", "name", *TICK_FIELDS]].reset_index(drop=True)
    t["tick"] = t["tick"].astype("int32")
    t["steamid"] = t["steamid"].astype("string")
    t["name"] = t["name"].astype("string")
    for col in FLOAT_FIELDS:
        t[col] = t[col].astype("float32")
    for col, dtype in INT_TYPES.items():
        t[col] = t[col].astype(dtype)
    for col in BOOL_FIELDS:
        t[col] = t[col].astype("boolean")
    for col in TEXT_FIELDS:
        t[col] = t[col].astype("string")
    punch = _aim_punch(t["aim_punch_angle"])
    position = t.columns.get_loc("aim_punch_angle")
    t = t.drop(columns="aim_punch_angle")
    for i, col in enumerate(AIM_PUNCH_COLUMNS):
        t.insert(position + i, col, punch[:, i])
    t["approximate_spotted_by"] = _steamid_lists(t["approximate_spotted_by"])
    return t


def _aim_punch(values: pd.Series) -> np.ndarray:
    rows = [v if v is not None and len(v) == 3 else (np.nan, np.nan, np.nan) for v in values]
    return np.array(rows, dtype=np.float32).reshape(-1, 3)


def _steamid_lists(values: pd.Series) -> pd.Series:
    """Lists of Steam IDs (numbers from the parser) as lists of text.

    Kept as plain Python lists: an Arrow list dtype is written into the Parquet file's
    pandas metadata in a form pandas cannot read back.
    """
    arr = pa.array(values.to_list(), type=pa.list_(pa.uint64()))
    arr = pc.cast(arr, pa.list_(pa.string()))
    return pd.Series(arr.to_pylist(), index=values.index, dtype="object")


def _text_steamids(df: pd.DataFrame) -> pd.DataFrame:
    df["steamid"] = df["steamid"].astype("string")
    return df


def parse_demo(path: Path) -> ParsedDemo:
    from demoparser2 import DemoParser

    parser = DemoParser(str(path))
    header = parser.parse_header()
    events = dict(parser.parse_events(EVENTS, player=EVENT_PLAYER_FIELDS, other=EVENT_OTHER_FIELDS))
    if "round_end" not in events:
        # Also guards parse_ticks: with no ticks it would parse every tick of the demo.
        raise DemoParseError("no round_end events")
    window = live_window(events)

    # Grenades first and trimmed at once: 7 rows in 8 have no position.
    grenades = parser.parse_grenades()
    grenades = grenades.loc[grenades["x"].notna(), GRENADE_COLUMNS].reset_index(drop=True)

    # From the tick before the window, for the health before a hit on its first tick.
    key_ticks = set(key_tick_list(events))
    alive_parts, key_parts = [], []
    for chunk in tick_chunks(max(window.start_tick - 1, 0), window.end_tick):
        raw = parser.parse_ticks(PARSED_TICK_FIELDS, ticks=list(chunk))
        if raw.empty:
            continue
        raw = _text_steamids(raw)
        key_parts.append(
            raw.loc[raw["tick"].isin(key_ticks), ["tick", "steamid", "name", *KEY_FIELDS]]
        )
        alive_parts.append(compact_alive(raw))
        del raw
    if not alive_parts:
        raise DemoParseError("no tick data in the live window")

    snapshots = parser.parse_ticks(
        SNAPSHOT_FIELDS, ticks=snapshot_tick_list(events, window.start_tick, window.end_tick)
    )
    return ParsedDemo(
        header=header,
        events=events,
        ticks=pd.concat(alive_parts, ignore_index=True),
        key_ticks=pd.concat(key_parts, ignore_index=True),
        snapshots=_text_steamids(snapshots),
        grenades=_text_steamids(grenades),
    )
