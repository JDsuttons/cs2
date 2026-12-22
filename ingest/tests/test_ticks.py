import numpy as np
import pandas as pd
import pytest

from cs2ingest.parse import compact_alive
from cs2ingest.rounds import RoundIndex, build_rounds, live_window
from cs2ingest.ticks import (
    TICK_COLUMNS,
    add_shooter_state,
    build_ticks_table,
    ground_speed,
    ground_speed_check,
    input_coverage,
)
from synthetic import TEAM_A, TEAM_B, regulation_winners, round_ticks, synthetic_match

WINNERS = regulation_winners(set(range(1, 7)), 15)


@pytest.fixture
def parsed():
    return synthetic_match(WINNERS)


def index_of(parsed) -> RoundIndex:
    window = live_window(parsed.events)
    return RoundIndex(build_rounds(parsed.events, parsed.key_ticks, window), window)


def set_tick_value(parsed, steamid: str, tick: int, **values) -> None:
    ticks = parsed.key_ticks
    [row] = ticks.index[(ticks["steamid"] == steamid) & (ticks["tick"] == tick)]
    for col, value in values.items():
        ticks.at[row, col] = value


class TestTicksTable:
    def test_alive_players_in_the_live_window_only(self, parsed) -> None:
        _, freeze, _ = round_ticks(parsed, 2)
        set_tick_value(parsed, TEAM_A[0], freeze, is_alive=False)
        table, _ = build_ticks_table(compact_alive(parsed.key_ticks), index_of(parsed), "m1")

        # 10 players x (freeze end + round end) x 15 live rounds, minus the dead one.
        # The knife round's rows are before the window.
        assert len(table) == 10 * 2 * 15 - 1
        assert table["is_alive"].all()
        assert table["round"].notna().all()
        assert not ((table["tick"] == freeze) & (table["steamid"] == TEAM_A[0])).any()
        assert list(table.columns) == TICK_COLUMNS
        assert table["match_id"].unique().tolist() == ["m1"]

    def test_rounding_and_types(self, parsed) -> None:
        _, freeze, _ = round_ticks(parsed, 1)
        set_tick_value(
            parsed,
            TEAM_B[0],
            freeze,
            X=1.26,
            velocity_Y=-3.04,
            yaw=12.3456,
            usercmd_viewangle_x=-0.004,
            aim_punch_angle=[1.234, -0.5, 0.0],
            approximate_spotted_by=[76561198000000000, 76561198000000001],
        )
        table, _ = build_ticks_table(compact_alive(parsed.key_ticks), index_of(parsed), "m1")
        row = table[(table["tick"] == freeze) & (table["steamid"] == TEAM_B[0])].iloc[0]

        assert row["X"] == np.float32(1.3)
        assert row["velocity_Y"] == np.float32(-3.0)
        assert row["yaw"] == np.float32(12.35)
        assert row["usercmd_viewangle_x"] == np.float32(-0.0)
        assert table["X"].dtype == np.float32
        assert table["yaw"].dtype == np.float32
        assert (row["aim_punch_x"], row["aim_punch_y"], row["aim_punch_z"]) == (
            np.float32(1.23),
            np.float32(-0.5),
            np.float32(0.0),
        )
        # Steam IDs are text everywhere, including inside lists.
        assert list(row["approximate_spotted_by"]) == ["76561198000000000", "76561198000000001"]
        assert str(table["steamid"].dtype) == "string"
        assert table["round_seconds"].iloc[0] == 0.0  # freeze end of round 1


def speed_frame(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["steamid", "tick", "round", "X", "Y", "is_airborne"]).astype(
        {"steamid": "string", "round": "Int64"}
    )


class TestGroundSpeed:
    def test_speed_from_consecutive_ticks(self) -> None:
        t = speed_frame(
            [
                ("p1", 10, 1, 0.0, 0.0, False),
                ("p2", 10, 1, 0.0, 0.0, False),
                ("p1", 11, 1, 3.0, 4.0, False),  # 5 units in one tick: 320 u/s
                ("p2", 11, 1, 0.0, 2.0, False),  # 128 u/s
            ]
        )
        assert ground_speed(t).tolist()[2:] == [320.0, 128.0]
        assert ground_speed(t).iloc[:2].isna().all()

    def test_no_speed_across_gaps_rounds_or_in_the_air(self) -> None:
        t = speed_frame(
            [
                ("p1", 10, 1, 0.0, 0.0, False),
                ("p1", 12, 1, 1.0, 0.0, False),  # gap: a tick is missing
                ("p1", 13, 2, 500.0, 0.0, False),  # new round: respawn teleport
                ("p1", 14, 2, 501.0, 0.0, True),  # airborne
                ("p1", 15, 2, 502.0, 0.0, False),  # previous tick airborne
                ("p1", 16, 2, 503.0, 0.0, False),
            ]
        )
        assert ground_speed(t).isna().tolist() == [True, True, True, True, True, False]

    def test_check_reports_max_and_ticks_over_the_limit(self) -> None:
        t = speed_frame(
            [
                ("p1", 10, 1, 0.0, 0.0, False),
                ("p1", 11, 1, 3.0, 4.0, False),
                ("p1", 12, 1, 5.0, 4.0, False),
            ]
        )
        check = ground_speed_check(t)
        assert check["max_ground_speed"] == 320.0
        assert check["ticks_over"] == 1
        assert (check["max_at_tick"], check["max_steamid"]) == (11, "p1")


def test_input_coverage() -> None:
    t = pd.DataFrame(
        {
            "usercmd_mouse_dx": [0, 3, -1, 0],
            "usercmd_mouse_dy": [0, 0, 0, 0],
            "usercmd_viewangle_x": [1.0, None, 2.0, 3.0],
            "usercmd_viewangle_y": [1.0, 1.0, 1.0, 1.0],
        }
    )
    coverage = input_coverage(t)
    assert coverage["rows"] == 4
    assert coverage["fields"]["usercmd_mouse_dx"] == {"non_null": 1.0, "non_zero": 0.5}
    assert coverage["fields"]["usercmd_mouse_dy"] == {"non_null": 1.0, "non_zero": 0.0}
    assert coverage["fields"]["usercmd_viewangle_x"] == {"non_null": 0.75, "non_zero": 0.75}


def test_shooter_state_on_the_shot_tick() -> None:
    ticks = pd.DataFrame(
        {
            "tick": [10, 10, 11],
            "steamid": pd.array(["p1", "p2", "p1"], dtype="string"),
            "yaw": np.array([90.0, -45.0, 91.0], dtype=np.float32),
            "pitch": np.array([1.5, 0.0, 1.0], dtype=np.float32),
            "velocity_X": np.array([3.0, 0.0, 0.0], dtype=np.float32),
            "velocity_Y": np.array([4.0, 0.0, 0.0], dtype=np.float32),
        }
    )
    shots = pd.DataFrame(
        {
            "tick": [10, 11, 12],
            "user_steamid": pd.array(["p1", "p1", "p2"], dtype="string"),
            "weapon": ["ak47"] * 3,
        },
        index=[5, 6, 7],
    )
    out = add_shooter_state(shots, ticks)

    assert out.index.tolist() == [5, 6, 7]
    assert out.loc[5, ["user_yaw", "user_pitch", "user_speed"]].tolist() == [90.0, 1.5, 5.0]
    assert out.loc[6, "user_speed"] == 0.0
    assert out.loc[7, ["user_yaw", "user_pitch", "user_speed"]].isna().all()  # no tick row
