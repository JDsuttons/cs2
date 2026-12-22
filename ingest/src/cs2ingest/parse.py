"""The only module that calls the demo parser.

Each parser call rereads the whole demo, so a demo gets one `parse_events` call for all
events and one `parse_ticks` call for tick data (CLAUDE.md). Everything downstream works
on the plain tables in `ParsedDemo`, so it can be tested without a demo.
"""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

# Events requested from the parser. Later tickets add the event tables' sources here.
EVENTS = [
    "begin_new_match",
    "round_start",
    "round_freeze_end",
    "round_end",
    "round_officially_ended",
    "cs_win_panel_match",
    "bomb_planted",
]
# Extra columns on every event, per player in it (`user_`, `attacker_`, ...) and per event.
EVENT_PLAYER_FIELDS = ["X", "Y", "Z", "team_num", "last_place_name"]
EVENT_OTHER_FIELDS = ["total_rounds_played"]

# Team state, read at round boundaries only. Ticket 04 replaces this with full tick data.
TEAM_TICK_FIELDS = ["team_num", "team_clan_name", "team_rounds_total"]


@dataclass
class ParsedDemo:
    header: dict[str, str]
    # Event name to table. An event that never fired is absent.
    events: dict[str, pd.DataFrame]
    # One row per player per requested tick: tick, steamid (text), name, TEAM_TICK_FIELDS.
    team_ticks: pd.DataFrame


class DemoParseError(Exception):
    pass


def parse_demo(path: Path) -> ParsedDemo:
    from demoparser2 import DemoParser

    parser = DemoParser(str(path))
    header = parser.parse_header()
    events = dict(parser.parse_events(EVENTS, player=EVENT_PLAYER_FIELDS, other=EVENT_OTHER_FIELDS))
    boundary_ticks = sorted(
        {
            int(tick)
            for name in ("round_freeze_end", "round_end")
            if name in events
            for tick in events[name]["tick"]
        }
    )
    if not boundary_ticks:
        # parse_ticks with no ticks would parse every tick of the demo.
        raise DemoParseError("no round_end or round_freeze_end events")
    team_ticks = parser.parse_ticks(TEAM_TICK_FIELDS, ticks=boundary_ticks)
    team_ticks["steamid"] = team_ticks["steamid"].astype("string")
    return ParsedDemo(header=header, events=events, team_ticks=team_ticks)
