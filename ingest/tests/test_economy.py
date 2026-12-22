import pandas as pd
import pytest

from cs2ingest.constants import ECO_MAX_TEAM_EQUIP_VALUE, FULL_BUY_MIN_TEAM_EQUIP_VALUE
from cs2ingest.economy import ECONOMY_COLUMNS, build_economy, buy_type
from cs2ingest.rounds import build_rounds, live_window
from synthetic import INVENTORY, TEAM_A, regulation_winners, round_ticks, synthetic_match

WINNERS = regulation_winners(set(range(1, 7)), 15)


@pytest.fixture
def parsed():
    return synthetic_match(WINNERS)


def economy_of(parsed) -> pd.DataFrame:
    window = live_window(parsed.events)
    rounds = build_rounds(parsed.events, parsed.key_ticks, window)
    return build_economy(parsed.key_ticks, parsed.snapshots, rounds, "m1")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, "eco"),
        (ECO_MAX_TEAM_EQUIP_VALUE - 1, "eco"),
        (ECO_MAX_TEAM_EQUIP_VALUE, "force"),
        (FULL_BUY_MIN_TEAM_EQUIP_VALUE - 1, "force"),
        (FULL_BUY_MIN_TEAM_EQUIP_VALUE, "full"),
    ],
)
def test_buy_type_thresholds(value: int, expected: str) -> None:
    assert buy_type(value) == expected


def test_one_row_per_player_per_round_per_phase(parsed) -> None:
    eco = economy_of(parsed)
    assert list(eco.columns) == ECONOMY_COLUMNS
    assert len(eco) == 10 * 15 * 2
    assert eco.groupby(["round", "phase"]).size().eq(10).all()
    assert set(eco["phase"]) == {"freeze_end", "round_end"}
    assert eco["inventory"].map(lambda items: list(items) == INVENTORY).all()
    first = eco[(eco["round"] == 1) & (eco["phase"] == "freeze_end")]
    assert first["tick"].unique().tolist() == [round_ticks(parsed, 1)[1]]
    assert set(first.loc[first["steamid"].isin(TEAM_A), "side"]) == {"CT"}


def test_buy_type_is_the_teams_freeze_end_value_on_both_phases(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 2)
    ticks = parsed.key_ticks
    team_a_at_freeze = (ticks["tick"] == freeze) & ticks["steamid"].isin(TEAM_A)
    ticks.loc[team_a_at_freeze, "current_equip_value"] = 4_500
    eco = economy_of(parsed)

    round2 = eco[eco["round"] == 2]
    team_a = round2[round2["steamid"].isin(TEAM_A)]
    team_b = round2[~round2["steamid"].isin(TEAM_A)]
    assert set(team_a["team_equip_value"]) == {22_500}
    assert set(team_a["buy_type"]) == {"full"}  # round_end rows too
    assert set(team_b["team_equip_value"]) == {1_000}
    assert set(team_b["buy_type"]) == {"eco"}
