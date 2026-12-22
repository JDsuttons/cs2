import pandas as pd
import pytest

from cs2ingest.rounds import (
    RoundIndex,
    RoundsError,
    build_rounds,
    live_window,
    parser_final_score,
)
from synthetic import CLANS, ROUND_TICKS, regulation_winners, synthetic_match

# The g011-ANC pattern: CT wins 1-6 and 8-11, T wins 7 and 12-15; 13-2 to team A.
G011_WINNERS = regulation_winners(set(range(1, 7)) | set(range(8, 12)), 15)


def rounds_of(parsed):
    window = live_window(parsed.events)
    return window, build_rounds(parsed.events, parsed.sampled_ticks, window)


def test_knife_round_is_dropped_and_rounds_number_from_1() -> None:
    parsed = synthetic_match(G011_WINNERS, knife=True)
    window, rounds = rounds_of(parsed)

    assert window.start_source == "begin_new_match"
    assert window.start_tick == parsed.events["begin_new_match"]["tick"].max()
    assert window.end_source == "cs_win_panel_match"
    assert len(rounds) == 15
    assert rounds["round"].tolist() == list(range(1, 16))
    # The knife round's round_end (the event's own round 1) is not a live round.
    assert rounds["end_tick"].min() > window.start_tick
    assert rounds["winner"].tolist() == G011_WINNERS


def test_no_knife_round() -> None:
    parsed = synthetic_match(G011_WINNERS, knife=False)
    window, rounds = rounds_of(parsed)

    assert len(rounds) == 15
    assert rounds["winner"].tolist() == G011_WINNERS
    assert rounds.loc[0, "start_tick"] == window.start_tick


def test_missing_win_panel_ends_window_at_last_round_end() -> None:
    parsed = synthetic_match(G011_WINNERS, win_panel=False)
    window, rounds = rounds_of(parsed)

    assert window.end_source == "round_end"
    assert window.end_tick == rounds["end_tick"].iloc[-1]
    assert len(rounds) == 15


def test_truncated_demo_counts_only_completed_rounds() -> None:
    parsed = synthetic_match(G011_WINNERS[:9], win_panel=False)
    _, rounds = rounds_of(parsed)
    assert len(rounds) == 9
    assert (rounds.iloc[-1]["t_score"], rounds.iloc[-1]["ct_score"]) == (1, 8)


def test_round_1_starts_at_the_window_even_if_round_start_fires_earlier() -> None:
    parsed = synthetic_match(G011_WINNERS)
    window, rounds = rounds_of(parsed)
    round_starts = parsed.events["round_start"]["tick"]
    assert round_starts[round_starts < window.start_tick].max() == window.start_tick - 3
    assert rounds.loc[0, "start_tick"] == window.start_tick


def test_boundaries_and_cleanup() -> None:
    _, rounds = rounds_of(synthetic_match(G011_WINNERS))
    second = rounds.iloc[1]
    assert second["freeze_end_tick"] == second["start_tick"] + 100
    assert second["end_tick"] == second["start_tick"] + 800
    # round_officially_ended fires twice; one cleanup tick per round.
    assert second["cleanup_tick"] == second["start_tick"] + 900
    # The match ends before the last round is officially ended.
    assert pd.isna(rounds.iloc[-1]["cleanup_tick"])


def test_sides_swap_at_half_and_score_follows_teams() -> None:
    _, rounds = rounds_of(synthetic_match(G011_WINNERS))

    first_half, second_half = rounds.iloc[:12], rounds.iloc[12:]
    assert set(first_half["ct_team_clan_name"]) == {CLANS["A"]}
    assert set(second_half["t_team_clan_name"]) == {CLANS["A"]}
    after_12 = rounds.iloc[11]
    assert (after_12["t_score"], after_12["ct_score"]) == (2, 10)
    after_13 = rounds.iloc[12]
    assert (after_13["t_score"], after_13["ct_score"]) == (11, 2)
    final = rounds.iloc[-1]
    assert (final["t_team_clan_name"], final["t_score"]) == (CLANS["A"], 13)
    assert (final["ct_team_clan_name"], final["ct_score"]) == (CLANS["B"], 2)


def test_overtime_numbers_and_swaps_like_g009() -> None:
    # g009-MIR: 36 rounds, sides swap after 12, 27 and 33, 19-17.
    winners = ["T", "T"] + ["CT"] * 4 + ["T"] * 7 + ["CT"] * 2 + ["T"] * 6
    winners += ["CT", "T", "CT", "T", "T", "CT", "T", "CT", "T", "CT", "T", "CT", "T", "CT", "T"]
    assert len(winners) == 36
    parsed = synthetic_match(winners)
    _, rounds = rounds_of(parsed)

    assert rounds["round"].tolist() == list(range(1, 37))
    a_on_ct = (rounds["ct_team_clan_name"] == CLANS["A"]).tolist()
    swaps = [r for r in range(1, 36) if a_on_ct[r - 1] != a_on_ct[r]]
    assert swaps == [12, 27, 33]
    final = rounds.iloc[-1]
    assert final["t_score"] + final["ct_score"] == 36
    assert parser_final_score(parsed.sampled_ticks, rounds) == {
        "T": int(final["t_score"]),
        "CT": int(final["ct_score"]),
    }


def test_score_matches_parser_team_rounds_total() -> None:
    parsed = synthetic_match(G011_WINNERS)
    _, rounds = rounds_of(parsed)
    assert parser_final_score(parsed.sampled_ticks, rounds) == {"T": 13, "CT": 2}


def test_parser_score_missing_is_none() -> None:
    parsed = synthetic_match(G011_WINNERS)
    parsed.sampled_ticks["team_rounds_total"] = pd.NA
    _, rounds = rounds_of(parsed)
    assert parser_final_score(parsed.sampled_ticks, rounds) == {"T": None, "CT": None}


def test_duplicate_round_end_is_counted_once() -> None:
    _, rounds = rounds_of(synthetic_match(G011_WINNERS, duplicate_round_end=4))
    assert len(rounds) == 15


def test_bomb_site_from_planter_place() -> None:
    plants = {2: "BombsiteA", 7: "BombsiteB", 9: "Middle"}
    _, rounds = rounds_of(synthetic_match(G011_WINNERS, plants=plants))
    sites = rounds.set_index("round")["bomb_site"]
    assert (sites[2], sites[7]) == ("A", "B")
    assert pd.isna(sites[9]) and pd.isna(sites[1])


def test_numeric_winner_values_are_mapped() -> None:
    parsed = synthetic_match(G011_WINNERS)
    parsed.events["round_end"]["winner"] = parsed.events["round_end"]["winner"].map(
        {"T": 2, "CT": 3}
    )
    _, rounds = rounds_of(parsed)
    assert rounds["winner"].tolist() == G011_WINNERS


def test_no_live_round_end_is_an_error() -> None:
    parsed = synthetic_match(G011_WINNERS, win_panel=False)
    parsed.events["round_end"] = parsed.events["round_end"].iloc[:1]  # knife round only
    with pytest.raises(RoundsError):
        live_window(parsed.events)


def test_missing_begin_new_match_starts_at_demo_start() -> None:
    parsed = synthetic_match(G011_WINNERS, knife=False)
    del parsed.events["begin_new_match"]
    window, rounds = rounds_of(parsed)
    assert (window.start_tick, window.start_source) == (0, "demo_start")
    assert len(rounds) == 15


class TestRoundIndex:
    def setup_method(self) -> None:
        parsed = synthetic_match(G011_WINNERS)
        self.window, self.rounds = rounds_of(parsed)
        self.index = RoundIndex(self.rounds, self.window)

    def test_ticks_map_to_rounds_and_seconds(self) -> None:
        r2 = self.rounds.iloc[1]
        ticks = pd.Series(
            [r2["start_tick"], r2["freeze_end_tick"], r2["freeze_end_tick"] + 64, r2["end_tick"]]
        )
        located = self.index.locate(ticks)
        assert located["round"].tolist() == [2, 2, 2, 2]
        assert located["round_seconds"].tolist() == [-100 / 64, 0.0, 1.0, 700 / 64]

    def test_exit_kills_belong_to_the_round_that_ended(self) -> None:
        r2, r3 = self.rounds.iloc[1], self.rounds.iloc[2]
        located = self.index.locate([r2["end_tick"] + 50, r3["start_tick"] - 1, r3["start_tick"]])
        assert located["round"].tolist() == [2, 2, 3]

    def test_ticks_outside_the_window_have_no_round(self) -> None:
        located = self.index.locate([0, self.window.start_tick - 1, self.window.end_tick + 1])
        assert located["round"].isna().all()
        assert located["round_seconds"].isna().all()

    def test_window_edges_are_inside(self) -> None:
        located = self.index.locate([self.window.start_tick, self.window.end_tick])
        assert located["round"].tolist() == [1, 15]

    def test_keeps_series_index(self) -> None:
        ticks = pd.Series([self.window.start_tick + ROUND_TICKS], index=[42])
        assert self.index.locate(ticks).index.tolist() == [42]
