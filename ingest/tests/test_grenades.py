import pandas as pd
import pytest

from cs2ingest.grenades import PATH_COLUMNS, THROW_COLUMNS, build_grenade_tables
from cs2ingest.rounds import RoundIndex, build_rounds, live_window
from synthetic import TEAM_A, TEAM_B, regulation_winners, round_ticks, synthetic_match

WINNERS = regulation_winners(set(range(1, 7)), 15)


@pytest.fixture
def parsed():
    return synthetic_match(WINNERS)


def index_of(parsed) -> RoundIndex:
    window = live_window(parsed.events)
    return RoundIndex(build_rounds(parsed.events, parsed.key_ticks, window), window)


def flight(grenade_type, entity, steamid, start, points):
    """Path rows from `start`, one tick per point."""
    return [
        {
            "grenade_type": grenade_type,
            "grenade_entity_id": entity,
            "x": x,
            "y": y,
            "z": z,
            "tick": start + i,
            "steamid": steamid,
            "name": f"player{steamid[-2:]}",
        }
        for i, (x, y, z) in enumerate(points)
    ]


def tables(parsed, rows, events=None):
    parsed.grenades = pd.DataFrame(rows).astype({"steamid": "string"})
    parsed.events.update(events or {})
    return build_grenade_tables(parsed.grenades, parsed.events, index_of(parsed), "m1")


def test_reused_entity_ids_split_into_throws(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 2)
    rows = flight("CFlashbangProjectile", 77, TEAM_A[0], freeze + 10, [(0, 0, 0)] * 3)
    rows += flight("CFlashbangProjectile", 77, TEAM_B[0], freeze + 50, [(5, 5, 5)] * 2)
    out = tables(parsed, rows)

    paths, throws = out["grenades"], out["grenade_throws"]
    assert list(paths.columns) == PATH_COLUMNS
    assert list(throws.columns) == THROW_COLUMNS
    assert paths["throw_id"].tolist() == [1, 1, 1, 2, 2]
    assert throws["thrower_steamid"].tolist() == [TEAM_A[0], TEAM_B[0]]
    assert throws["path_rows"].tolist() == [3, 2]
    assert throws["grenade"].tolist() == ["flash", "flash"]
    assert throws["round"].tolist() == [2, 2]


def test_short_gaps_stay_in_one_throw(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 2)
    rows = flight("CSmokeGrenadeProjectile", 8, TEAM_A[0], freeze, [(0, 0, 0)] * 4)
    # The parser skipped 5 ticks of the same flight, then 40 ticks: a new throw.
    rows += flight("CSmokeGrenadeProjectile", 8, TEAM_A[0], freeze + 9, [(1, 0, 0)] * 4)
    rows += flight("CSmokeGrenadeProjectile", 8, TEAM_A[0], freeze + 53, [(2, 0, 0)] * 4)
    throws = tables(parsed, rows)["grenade_throws"]
    assert throws["path_rows"].tolist() == [8, 4]


def test_throw_and_landing_points(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 1)
    # Flies for three ticks, then rests at (3, 0, 0) for three more.
    points = [(0, 0, 10), (1, 0, 8), (2, 0, 4), (3, 0, 0), (3, 0, 0), (3.02, 0, 0)]
    out = tables(parsed, flight("CSmokeGrenadeProjectile", 5, TEAM_A[1], freeze, points))
    throw = out["grenade_throws"].iloc[0]

    assert (throw["tick"], throw["throw_x"], throw["throw_z"]) == (freeze, 0.0, 10.0)
    assert (throw["land_tick"], throw["land_x"], throw["land_z"]) == (freeze + 3, 3.0, 0.0)
    assert throw["last_tick"] == freeze + 5


def test_still_moving_on_last_row_lands_there(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 1)
    points = [(0, 0, 10), (1, 0, 11), (2, 0, 12)]  # a flash going off in the air
    out = tables(parsed, flight("CFlashbangProjectile", 5, TEAM_A[1], freeze, points))
    assert out["grenade_throws"].loc[0, "land_tick"] == freeze + 2


def test_detonations_link_by_entity_and_molotovs_by_thrower(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 3)
    he = flight("CHEGrenadeProjectile", 40, TEAM_B[2], freeze, [(1, 1, 1)] * 5)
    molly = flight("CMolotovProjectile", 41, TEAM_B[3], freeze + 1, [(2, 2, 2)] * 4)
    other = flight("CHEGrenadeProjectile", 42, TEAM_B[4], freeze + 2, [(3, 3, 3)] * 3)
    events = {
        "hegrenade_detonate": pd.DataFrame(
            [
                {"tick": freeze + 2, "entityid": 40, "x": 1.0, "y": 1.0, "z": 1.0},
                # Same entity id much later: another grenade, not this one.
                {"tick": freeze + 900, "entityid": 42, "x": 9.0, "y": 9.0, "z": 9.0},
            ]
        ),
        "inferno_startburn": pd.DataFrame(
            [
                {
                    "tick": freeze + 5,
                    "entityid": 999,  # the fire is a new entity
                    "user_steamid": TEAM_B[3],
                    "x": 2.0,
                    "y": 2.0,
                    "z": 2.5,
                }
            ]
        ),
    }
    throws = tables(parsed, he + molly + other, events)["grenade_throws"].set_index(
        "grenade_entity_id"
    )

    assert throws.loc[40, ["detonation", "detonation_tick"]].tolist() == [
        "hegrenade_detonate",
        freeze + 2,
    ]
    assert throws.loc[41, ["detonation", "detonation_tick", "detonation_z"]].tolist() == [
        "inferno_startburn",
        freeze + 5,
        2.5,
    ]
    assert pd.isna(throws.loc[42, "detonation"])


def test_rows_outside_the_live_window_are_dropped(parsed) -> None:
    # The knife round is before the window.
    rows = flight("CDecoyProjectile", 9, TEAM_A[0], 300, [(0, 0, 0)] * 3)
    out = tables(parsed, rows)
    assert out["grenades"].empty
    assert out["grenade_throws"].empty
