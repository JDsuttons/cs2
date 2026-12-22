"""Build parser-shaped tables for a made-up match, so round logic is tested without a demo.

Mirrors what demoparser2 returned for demos/g011-ANC.dem: a warmup begin_new_match at
tick 0, an optional knife round, round 1's round_start a few ticks before the final
begin_new_match, round_officially_ended twice per round except the last, and team state
read at freeze-end and round-end ticks.
"""

import pandas as pd

from cs2ingest.parse import GRENADE_COLUMNS, SCOREBOARD_FIELDS, ParsedDemo, compact_alive

ROUND_TICKS = 1000
TEAM_A = [f"7656119800000000{i}" for i in range(5)]  # CT in round 1
TEAM_B = [f"7656119800000001{i}" for i in range(5)]
CLANS = {"A": "team_alpha", "B": "team_bravo"}
INVENTORY = ["knife", "USP-S"]

# One alive player standing still at spawn, with the types parse_ticks returns.
TICK_DEFAULTS = {
    **dict.fromkeys(["X", "Y", "Z", "yaw", "pitch", "velocity_X", "velocity_Y", "velocity_Z"], 0.0),
    **dict.fromkeys(["duck_amount", "flash_duration", "accuracy_penalty"], 0.0),
    **dict.fromkeys(["usercmd_viewangle_x", "usercmd_viewangle_y"], 0.0),
    **dict.fromkeys(
        ["is_airborne", "is_walking", "ducking", "has_helmet", "has_defuser", "is_defusing"],
        False,
    ),
    **dict.fromkeys(["in_bomb_zone", "in_buy_zone", "is_in_reload", "is_scoped", "spotted"], False),
    "is_alive": True,
    "move_type": 2,
    "last_place_name": "Middle",
    "health": 100,
    "armor_value": 0,
    "active_weapon_name": "USP-S",
    "active_weapon_ammo": 12.0,
    "total_ammo_left": 24.0,
    "shots_fired": 0,
    "aim_punch_angle": [0.0, 0.0, 0.0],
    "zoom_lvl": 0.0,
    "usercmd_mouse_dx": 0,
    "usercmd_mouse_dy": 0,
    "approximate_spotted_by": [],
    "balance": 800,
    "current_equip_value": 200,
    **dict.fromkeys(SCOREBOARD_FIELDS, 0),
    "start_balance": 800,
    "cash_spent_this_round": 0,
    "round_start_equip_value": 200,
    "ping": 10,
}


def regulation_and_overtime_swaps(rounds: int) -> set[int]:
    """Rounds after which sides swap: halftime at 12, then mid-overtime (27, 33, ...)."""
    swaps = {12}
    swaps.update(range(27, rounds, 6))
    return swaps


def synthetic_match(
    winners: list[str],
    *,
    knife: bool = True,
    win_panel: bool = True,
    swaps_after: set[int] | None = None,
    plants: dict[int, str] | None = None,
    duplicate_round_end: int | None = None,
    header: dict[str, str] | None = None,
) -> ParsedDemo:
    """`winners` is the winning side ("T" or "CT") of each live round, from round 1.

    `plants` maps a live round to the planter's place name, e.g. {3: "BombsiteA"}.
    """
    swaps_after = (
        regulation_and_overtime_swaps(len(winners)) if swaps_after is None else swaps_after
    )
    plants = plants or {}
    ev: dict[str, list[dict]] = {
        name: []
        for name in (
            "begin_new_match",
            "round_start",
            "round_freeze_end",
            "round_end",
            "round_officially_ended",
            "cs_win_panel_match",
            "bomb_planted",
        )
    }
    team_rows: list[dict] = []

    def team_state(tick: int, a_side: str, wins: dict[str, int]) -> None:
        for team, ids in (("A", TEAM_A), ("B", TEAM_B)):
            side = a_side if team == "A" else ("T" if a_side == "CT" else "CT")
            for steamid in ids:
                team_rows.append(
                    {
                        "tick": tick,
                        "steamid": steamid,
                        "name": f"player{steamid[-2:]}",
                        **TICK_DEFAULTS,
                        "team_num": 2 if side == "T" else 3,
                        "team_clan_name": CLANS[team],
                        "team_rounds_total": wins[team],
                    }
                )

    ev["begin_new_match"].append({"tick": 0})
    tick = 100
    if knife:
        ev["round_start"].append({"tick": tick, "round": 1})
        ev["round_freeze_end"].append({"tick": tick + 100})
        ev["round_end"].append(
            {"tick": tick + 800, "round": 1, "winner": "CT", "reason": "t_killed"}
        )
        team_state(tick + 100, "CT", {"A": 0, "B": 0})
        team_state(tick + 800, "CT", {"A": 1, "B": 0})  # knife win, reset at match start
        tick += ROUND_TICKS
    # Round 1 starts 3 ticks before begin_new_match, as on g011-ANC.
    match_start = tick + 3
    ev["begin_new_match"].append({"tick": match_start})

    a_side = "CT"
    wins = {"A": 0, "B": 0}
    for i, winner in enumerate(winners, start=1):
        start = tick
        freeze, end, cleanup = start + 100, start + 800, start + 900
        ev["round_start"].append({"tick": start, "round": i + knife})
        ev["round_freeze_end"].append({"tick": freeze})
        team_state(freeze, a_side, wins)
        if i in plants:
            ev["bomb_planted"].append(
                {"tick": start + 400, "site": 302, "user_last_place_name": plants[i]}
            )
        wins["A" if winner == a_side else "B"] += 1
        row = {"tick": end, "round": i + knife, "winner": winner, "reason": "x_killed"}
        ev["round_end"].append(row)
        if i == duplicate_round_end:
            ev["round_end"].append(dict(row))
        team_state(end, a_side, wins)
        if i < len(winners):
            ev["round_officially_ended"] += [{"tick": cleanup}, {"tick": cleanup}]
        if i in swaps_after:
            a_side = "T" if a_side == "CT" else "CT"
        tick += ROUND_TICKS
    if win_panel:
        ev["cs_win_panel_match"].append({"tick": tick - ROUND_TICKS + 950})

    events = {name: pd.DataFrame(rows) for name, rows in ev.items() if rows}
    # parse_ticks rows at the key ticks; extra columns are harmless downstream.
    key_ticks = pd.DataFrame(team_rows).astype({"steamid": "string"})
    snapshots = key_ticks[["tick", "steamid", "name"]].assign(
        inventory=[list(INVENTORY) for _ in range(len(key_ticks))]
    )
    return ParsedDemo(
        header=header or {"map_name": "de_test", "patch_version": "14074"},
        events=events,
        ticks=compact_alive(key_ticks),
        key_ticks=key_ticks,
        snapshots=snapshots,
        grenades=pd.DataFrame({c: [] for c in GRENADE_COLUMNS}),
    )


def regulation_winners(ct_rounds: set[int], total: int) -> list[str]:
    return ["CT" if r in ct_rounds else "T" for r in range(1, total + 1)]


def side_of(parsed: ParsedDemo, steamid: str, tick: int) -> int:
    """team_num of a player at the closest sampled tick at or before `tick` (else the first)."""
    st = parsed.key_ticks
    rows = st[st["steamid"] == steamid].sort_values("tick")
    before = rows[rows["tick"] <= tick]
    return int((before if len(before) else rows.iloc[:1])["team_num"].iloc[-1])


def add_event(parsed: ParsedDemo, name: str, rows: list[dict]) -> None:
    """Append rows to an event table, filling `*_team_num` from the ticks."""
    filled = []
    for row in rows:
        row = dict(row)
        for role in ("user", "attacker", "assister"):
            steamid = row.get(f"{role}_steamid")
            if steamid is not None and f"{role}_team_num" not in row:
                row[f"{role}_team_num"] = side_of(parsed, steamid, row["tick"])
        filled.append(row)
    new = pd.DataFrame(filled)
    old = parsed.events.get(name)
    parsed.events[name] = new if old is None else pd.concat([old, new], ignore_index=True)


def set_health(parsed: ParsedDemo, steamid: str, tick: int, health: int) -> None:
    """Record a player's health on one tick, as parse_ticks would for the tick before a hit."""
    st = parsed.key_ticks
    template = st[st["steamid"] == steamid].iloc[[0]].copy()
    template["tick"] = tick
    template["health"] = health
    parsed.key_ticks = pd.concat([st, template], ignore_index=True)


def round_ticks(parsed: ParsedDemo, live_round: int) -> tuple[int, int, int]:
    """(start, freeze_end, end) ticks of a live round in a synthetic match."""
    begins = parsed.events["begin_new_match"]["tick"].max()
    starts = parsed.events["round_start"]["tick"]
    start = int(starts[starts >= begins - 3].iloc[live_round - 1])
    return start, start + 100, start + 800
