"""Live match window, round numbering, boundaries, sides and score.

Recipes from docs/data-capture.md ("Live match and rounds"). Pure functions over the
parser's tables: no file access.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

TICK_RATE = 64
T, CT = "T", "CT"
TEAM_NUM_SIDE = {2: T, 3: CT}

# round_end's `winner` has been text and team numbers in different parser versions.
WINNER_SIDE = {"T": T, "CT": CT, "TERRORIST": T, "2": T, "3": CT, 2: T, 3: CT}

ROUND_COLUMNS = [
    "round",
    "start_tick",
    "freeze_end_tick",
    "end_tick",
    "cleanup_tick",
    "winner",
    "reason",
    "t_score",
    "ct_score",
    "t_team_clan_name",
    "ct_team_clan_name",
    "bomb_site",
]


class RoundsError(Exception):
    pass


@dataclass(frozen=True)
class LiveWindow:
    start_tick: int
    end_tick: int
    # "begin_new_match", or "demo_start" when the event is missing.
    start_source: str
    # "cs_win_panel_match", or "round_end" for a truncated demo.
    end_source: str

    def to_meta(self) -> dict:
        return {
            "start_tick": self.start_tick,
            "end_tick": self.end_tick,
            "start_source": self.start_source,
            "end_source": self.end_source,
        }


def _ticks(events: dict[str, pd.DataFrame], name: str) -> np.ndarray:
    df = events.get(name)
    if df is None or df.empty:
        return np.array([], dtype=np.int64)
    return np.sort(df["tick"].to_numpy(dtype=np.int64))


def live_window(events: dict[str, pd.DataFrame]) -> LiveWindow:
    """From the last begin_new_match to cs_win_panel_match, else to the last round_end."""
    begins = _ticks(events, "begin_new_match")
    start, start_source = (int(begins[-1]), "begin_new_match") if len(begins) else (0, "demo_start")

    ends = _ticks(events, "round_end")
    panels = _ticks(events, "cs_win_panel_match")
    panels = panels[panels > start]
    if len(panels):
        end, end_source = int(panels[-1]), "cs_win_panel_match"
    else:
        live_ends = ends[ends > start]
        if not len(live_ends):
            raise RoundsError(f"no round_end after the match start (tick {start})")
        end, end_source = int(live_ends[-1]), "round_end"
    return LiveWindow(start, end, start_source, end_source)


def _last_in(ticks: np.ndarray, low: float, high: float) -> int | None:
    """Last tick with low < tick <= high."""
    inside = ticks[(ticks > low) & (ticks <= high)]
    return int(inside[-1]) if len(inside) else None


def _first_in(ticks: np.ndarray, low: float, high: float) -> int | None:
    """First tick with low < tick <= high."""
    inside = ticks[(ticks > low) & (ticks <= high)]
    return int(inside[0]) if len(inside) else None


def build_rounds(
    events: dict[str, pd.DataFrame], sampled_ticks: pd.DataFrame, window: LiveWindow
) -> pd.DataFrame:
    """One row per live round, columns ROUND_COLUMNS."""
    round_end = events.get("round_end")
    if round_end is None or round_end.empty:
        raise RoundsError("no round_end events")
    ends = (
        round_end[(round_end["tick"] > window.start_tick) & (round_end["tick"] <= window.end_tick)]
        .sort_values("tick", kind="stable")
        .drop_duplicates("tick")
        .reset_index(drop=True)
    )
    if ends.empty:
        raise RoundsError("no round_end inside the live window")

    starts = _ticks(events, "round_start")
    freezes = _ticks(events, "round_freeze_end")
    cleanups = np.unique(_ticks(events, "round_officially_ended"))  # fires twice per round
    end_ticks = ends["tick"].to_numpy(dtype=np.int64)

    # Round 1 looks back to the last round_end before the window (the knife round), so
    # its round_start is found even when it fires a few ticks before begin_new_match.
    before = _ticks(events, "round_end")
    before = before[before <= window.start_tick]
    first_low = float(before[-1]) if len(before) else -np.inf

    rows = []
    for i, end in enumerate(end_ticks):
        low = first_low if i == 0 else float(end_ticks[i - 1])
        freeze = _last_in(freezes, max(low, window.start_tick - 1) if i == 0 else low, end)
        start = _last_in(starts, low, freeze if freeze is not None else end)
        if i == 0:
            start = window.start_tick if start is None else max(start, window.start_tick)
        elif start is None:
            start = int(end_ticks[i - 1]) + 1
        rows.append(
            {
                "round": i + 1,
                "start_tick": start,
                "freeze_end_tick": freeze,
                "end_tick": int(end),
            }
        )
    for i, row in enumerate(rows):
        next_start = rows[i + 1]["start_tick"] if i + 1 < len(rows) else window.end_tick
        row["cleanup_tick"] = _first_in(cleanups, row["end_tick"] - 1, next_start)

    rounds = pd.DataFrame(rows)
    rounds["winner"] = [WINNER_SIDE.get(w) for w in ends["winner"]]
    rounds["reason"] = ends["reason"].astype("string") if "reason" in ends else pd.NA
    rounds = rounds.join(_sides_and_score(rounds, sampled_ticks))
    rounds["bomb_site"] = _bomb_sites(rounds, events.get("bomb_planted"))
    for col in ("freeze_end_tick", "cleanup_tick", "t_score", "ct_score"):
        rounds[col] = rounds[col].astype("Int64")
    for col in ("winner", "t_team_clan_name", "ct_team_clan_name", "bomb_site"):
        rounds[col] = rounds[col].astype("string")
    return rounds[ROUND_COLUMNS]


def _players_at(sampled_ticks: pd.DataFrame, tick: int | None) -> pd.DataFrame:
    if tick is None or sampled_ticks.empty:
        return sampled_ticks.iloc[0:0]
    at = sampled_ticks[sampled_ticks["tick"] == tick]
    return at[at["team_num"].isin(TEAM_NUM_SIDE)]


def _clan(players: pd.DataFrame, team_num: int) -> str | None:
    names = players.loc[players["team_num"] == team_num, "team_clan_name"].dropna()
    names = names[names.astype(str).str.len() > 0]
    return str(names.mode().iloc[0]) if len(names) else None


def _sides_and_score(rounds: pd.DataFrame, sampled_ticks: pd.DataFrame) -> pd.DataFrame:
    """Each team's side per round, from its players' team_num at freeze end.

    Team A is the team on CT in round 1. Its side in a later round is where most of its
    round-1 players are, so halftime and overtime swaps need no rules, and a substitute
    joining later does not confuse it. Scores count winners, not team_rounds_total.
    """
    first = _players_at(sampled_ticks, rounds.loc[0, "freeze_end_tick"])
    team_a = set(first.loc[first["team_num"] == 3, "steamid"])
    team_a_side = CT
    wins = {"A": 0, "B": 0}
    out = []
    for row in rounds.itertuples():
        players = _players_at(sampled_ticks, row.freeze_end_tick)
        on_a = players[players["steamid"].isin(team_a)]
        if len(on_a):
            team_a_side = TEAM_NUM_SIDE[int(on_a["team_num"].mode().iloc[0])]
        winner = WINNER_SIDE.get(row.winner)
        if winner is not None:
            wins["A" if winner == team_a_side else "B"] += 1
        t_team, ct_team = ("A", "B") if team_a_side == T else ("B", "A")
        out.append(
            {
                "t_score": wins[t_team],
                "ct_score": wins[ct_team],
                "t_team_clan_name": _clan(players, 2),
                "ct_team_clan_name": _clan(players, 3),
            }
        )
    return pd.DataFrame(out, index=rounds.index)


def _bomb_sites(rounds: pd.DataFrame, planted: pd.DataFrame | None) -> list[str | None]:
    """Site letter from the planter's place name; the event's `site` is an entity id."""
    sites: list[str | None] = [None] * len(rounds)
    if planted is None or planted.empty or "user_last_place_name" not in planted:
        return sites
    for i, row in enumerate(rounds.itertuples()):
        in_round = planted[(planted["tick"] > row.start_tick) & (planted["tick"] <= row.end_tick)]
        if in_round.empty:
            continue
        place = str(in_round.iloc[-1]["user_last_place_name"] or "")
        if place.startswith("Bombsite") and len(place) == len("BombsiteA"):
            sites[i] = place[-1]
    return sites


def parser_final_score(sampled_ticks: pd.DataFrame, rounds: pd.DataFrame) -> dict[str, int | None]:
    """The parser's own team_rounds_total per side at the last live round_end."""
    at = _players_at(sampled_ticks, int(rounds["end_tick"].iloc[-1]))
    score: dict[str, int | None] = {}
    for team_num, side in TEAM_NUM_SIDE.items():
        totals = at.loc[at["team_num"] == team_num, "team_rounds_total"].dropna()
        score[side] = int(totals.max()) if len(totals) else None
    return score


class RoundIndex:
    """Maps any tick to its live round and seconds since that round's freeze end.

    A round runs from its start tick to the tick before the next round starts, so kills
    after round_end (exit kills) stay with the round that just ended. Round 1 starts at
    the window start. Ticks outside the live window get no round.
    """

    def __init__(self, rounds: pd.DataFrame, window: LiveWindow):
        self.window = window
        starts = rounds["start_tick"].to_numpy(dtype=np.int64).copy()
        starts[0] = min(starts[0], window.start_tick)
        self._starts = starts
        self._numbers = rounds["round"].to_numpy(dtype=np.int64)
        # A round without a freeze end (truncated) times from its start instead.
        freezes = (
            rounds["freeze_end_tick"]
            .astype("Float64")
            .fillna(rounds["start_tick"].astype("Float64"))
        )
        self._freezes = freezes.to_numpy(dtype=np.float64)

    def locate(self, ticks) -> pd.DataFrame:
        """Columns `round` (Int64) and `round_seconds` (Float64), aligned with `ticks`."""
        index = ticks.index if isinstance(ticks, pd.Series) else None
        values = np.asarray(ticks, dtype=np.int64)
        pos = np.searchsorted(self._starts, values, side="right") - 1
        inside = (pos >= 0) & (values >= self.window.start_tick) & (values <= self.window.end_tick)
        safe = np.clip(pos, 0, len(self._starts) - 1)
        rounds = pd.array(np.where(inside, self._numbers[safe], 0), dtype="Int64")
        rounds[~inside] = pd.NA
        seconds = pd.array((values - self._freezes[safe]) / TICK_RATE, dtype="Float64")
        seconds[~inside] = pd.NA
        return pd.DataFrame({"round": rounds, "round_seconds": seconds}, index=index)
