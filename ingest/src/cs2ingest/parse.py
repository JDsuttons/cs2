"""The only module that calls the demo parser.

Each parser call rereads the whole demo, so a demo gets one `parse_events` call for all
events and one `parse_ticks` call for tick data (CLAUDE.md). Everything downstream works
on the plain tables in `ParsedDemo`, so it can be tested without a demo.
"""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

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

# The game's own scoreboard: the ground truth for every stat built from events.
SCOREBOARD_FIELDS = [
    "kills_total",
    "deaths_total",
    "assists_total",
    "headshot_kills_total",
    "damage_total",
    "utility_damage_total",
]
# Player state at selected ticks only: round boundaries (teams, score, scoreboard) and the
# tick before each player_hurt (health, for capped damage). Ticket 04 replaces this with
# full tick data.
SAMPLED_TICK_FIELDS = [
    "team_num",
    "team_clan_name",
    "team_rounds_total",
    "health",
    *SCOREBOARD_FIELDS,
]


@dataclass
class ParsedDemo:
    header: dict[str, str]
    # Event name to table. An event that never fired is absent.
    events: dict[str, pd.DataFrame]
    # One row per player per sampled tick: tick, steamid (text), name, SAMPLED_TICK_FIELDS.
    sampled_ticks: pd.DataFrame


class DemoParseError(Exception):
    pass


def sampled_tick_list(events: dict[str, pd.DataFrame]) -> list[int]:
    ticks: set[int] = set()
    for name in ("round_freeze_end", "round_end"):
        if name in events:
            ticks.update(int(t) for t in events[name]["tick"])
    if "player_hurt" in events:
        ticks.update(int(t) - 1 for t in events["player_hurt"]["tick"] if t > 0)
    return sorted(ticks)


def parse_demo(path: Path) -> ParsedDemo:
    from demoparser2 import DemoParser

    parser = DemoParser(str(path))
    header = parser.parse_header()
    events = dict(parser.parse_events(EVENTS, player=EVENT_PLAYER_FIELDS, other=EVENT_OTHER_FIELDS))
    if "round_end" not in events:
        # Also guards parse_ticks: with no ticks it would parse every tick of the demo.
        raise DemoParseError("no round_end events")
    sampled_ticks = parser.parse_ticks(SAMPLED_TICK_FIELDS, ticks=sampled_tick_list(events))
    sampled_ticks["steamid"] = sampled_ticks["steamid"].astype("string")
    return ParsedDemo(header=header, events=events, sampled_ticks=sampled_ticks)
