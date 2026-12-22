"""Integration tests on the fixture demo. Skipped when demos/g011-ANC.dem is absent."""

import json
from pathlib import Path

import pandas as pd
import pytest

from cs2ingest.config import current_versions
from cs2ingest.ingest import Status, run_ingest


@pytest.fixture(scope="module")
def ingested(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict, Path]:
    from conftest import FIXTURE_DEMO

    if not FIXTURE_DEMO.is_file():
        pytest.skip(f"fixture demo not found at {FIXTURE_DEMO}; put g011-ANC.dem in demos/")
    data = tmp_path_factory.mktemp("data")
    [result] = run_ingest([FIXTURE_DEMO], data, current_versions())
    assert result.status is Status.OK, result.detail
    folder = data / "matches" / result.match_id
    return json.loads((folder / "meta.json").read_text(encoding="utf-8")), folder


def test_meta_and_header(ingested: tuple[dict, Path]) -> None:
    meta, folder = ingested
    assert meta["parser_version"] == "0.42.2"
    assert meta["header"]["map_name"] == "de_ancient"
    assert meta["header"]["patch_version"] == "14074"
    header = pd.read_parquet(folder / "header.parquet")
    assert header.loc[0, "map_name"] == "de_ancient"


def test_live_window_and_round_count(ingested: tuple[dict, Path]) -> None:
    meta, _ = ingested
    assert meta["live_window"] == {
        "start_tick": 2786,
        "end_tick": 85544,
        "start_source": "begin_new_match",
        "end_source": "cs_win_panel_match",
    }
    assert meta["round_count"] == 15
    assert meta["row_counts"]["rounds"] == 15


def test_rounds_match_the_ticket(ingested: tuple[dict, Path]) -> None:
    _, folder = ingested
    rounds = pd.read_parquet(folder / "rounds.parquet").set_index("round")

    assert rounds.index.tolist() == list(range(1, 16))
    ct_wins = [*range(1, 7), *range(8, 12)]
    assert rounds["winner"].to_dict() == {r: "CT" if r in ct_wins else "T" for r in range(1, 16)}
    # Sides swap after round 12.
    assert set(rounds.loc[1:12, "ct_team_clan_name"]) == {"team_nikiminajh"}
    assert set(rounds.loc[13:15, "t_team_clan_name"]) == {"team_nikiminajh"}
    final = rounds.loc[15]
    assert (final["t_team_clan_name"], final["t_score"]) == ("team_nikiminajh", 13)
    assert (final["ct_team_clan_name"], final["ct_score"]) == ("team_Swinny1", 2)
    assert rounds.loc[1, "start_tick"] == 2786
    assert pd.isna(rounds.loc[15, "cleanup_tick"])


def test_final_score_matches_parser(ingested: tuple[dict, Path]) -> None:
    meta, _ = ingested
    assert meta["final_score"] == {
        "T": {
            "team_clan_name": "team_nikiminajh",
            "rounds_won": 13,
            "parser_team_rounds_total": 13,
        },
        "CT": {"team_clan_name": "team_Swinny1", "rounds_won": 2, "parser_team_rounds_total": 2},
    }


# Rows per event table before the live-window filter (docs/data-capture.md, "Event tables").
DOCUMENTED_RAW_COUNTS = {
    "kills": 115,
    "damage": 445,
    "shots": 2628,
    "blinds": 145,
    "utility": 359,
    "bomb": 82,
}


def test_raw_event_counts_match_data_capture(ingested: tuple[dict, Path]) -> None:
    meta, _ = ingested
    raw = meta["event_counts_raw"]
    assert {k: raw[k] for k in DOCUMENTED_RAW_COUNTS} == DOCUMENTED_RAW_COUNTS
    assert abs(raw["items"] - 5600) < 100  # "about 5,600"


def test_every_kill_has_a_weapon(ingested: tuple[dict, Path]) -> None:
    _, folder = ingested
    kills = pd.read_parquet(folder / "kills.parquet")
    assert len(kills) > 0
    assert kills["weapon"].notna().all() and (kills["weapon"] != "").all()


def test_event_stats_match_the_scoreboard(ingested: tuple[dict, Path]) -> None:
    """Ticket 05: all six stats exact for every player."""
    from cs2ingest.check import check_match

    _, folder = ingested
    report = check_match(folder)
    assert report["steamid"].nunique() == 10
    assert len(report) == 60
    diffs = report[report["difference"] != 0]
    assert diffs.empty, diffs.to_string()


def test_grenade_impacts_are_left_out_of_utility_damage(ingested: tuple[dict, Path]) -> None:
    # The four 1-damage hits by grenades in flight that made utility damage 1 point high.
    _, folder = ingested
    damage = pd.read_parquet(folder / "damage.parquet")
    impacts = damage[damage["is_grenade_impact"]]
    he_or_fire = impacts[impacts["weapon"].isin(["hegrenade", "molotov", "incgrenade"])]
    assert sorted(he_or_fire["weapon"]) == ["hegrenade", "hegrenade", "hegrenade", "molotov"]
    assert (impacts["dmg_health"] == 1).all()
    assert not impacts["is_utility"].any()


def test_ticks_table(ingested: tuple[dict, Path]) -> None:
    meta, folder = ingested
    # docs/data-capture.md: 622,396 alive player-ticks; within a few if the window moves.
    assert abs(meta["row_counts"]["ticks"] - 622_396) <= 5
    size_mb = (folder / "ticks.parquet").stat().st_size / 2**20
    assert size_mb < 20, f"ticks.parquet is {size_mb:.1f} MB"
    ticks = pd.read_parquet(folder / "ticks.parquet", columns=["round", "is_alive", "steamid"])
    assert ticks["round"].notna().all() and ticks["is_alive"].all()
    assert ticks["steamid"].nunique() == 10


def test_input_coverage_and_logged_checks(ingested: tuple[dict, Path]) -> None:
    meta, _ = ingested
    coverage = meta["input_coverage"]
    assert coverage["rows"] == meta["row_counts"]["ticks"]
    assert all(f["non_null"] == 1.0 for f in coverage["fields"].values())
    # Logged, not enforced (ticket 04): only that they are recorded.
    assert meta["checks"]["ground_speed"]["max_ground_speed"] > 0
    assert meta["ingest_stats"]["seconds"] > 0
    assert meta["ingest_stats"]["peak_memory_mb"] > 0


def test_grenades(ingested: tuple[dict, Path]) -> None:
    meta, folder = ingested
    assert meta["row_counts"]["grenades"] == 145_956
    throws = pd.read_parquet(folder / "grenade_throws.parquet")
    assert throws.groupby("grenade").size().to_dict() == {
        "decoy": 3,
        "flash": 78,
        "he": 58,
        "molotov": 55,
        "smoke": 65,
    }
    # Every smoke, flash, HE and decoy goes off; 49 molotovs caught fire (49 startburns).
    linked = throws["detonation"].notna().groupby(throws["grenade"]).sum().to_dict()
    assert linked == {"decoy": 3, "flash": 78, "he": 58, "molotov": 49, "smoke": 65}
    assert (throws["land_tick"] >= throws["tick"]).all()


def test_economy(ingested: tuple[dict, Path]) -> None:
    meta, folder = ingested
    assert meta["row_counts"]["economy"] == 300
    eco = pd.read_parquet(folder / "economy.parquet")
    assert eco.groupby(["round", "phase"]).size().eq(10).all()
    assert eco["buy_type"].notna().all()
    # Everyone holds something at freeze end; the dead hold nothing at round end.
    freeze = eco[eco["phase"] == "freeze_end"]
    assert freeze["inventory"].map(len).gt(0).all()


def test_shots_have_the_shooters_aim_and_speed(ingested: tuple[dict, Path]) -> None:
    _, folder = ingested
    shots = pd.read_parquet(folder / "shots.parquet")
    state = shots[["user_yaw", "user_pitch", "user_speed"]]
    assert state.notna().all(axis=1).mean() > 0.99
    assert shots["user_speed"].max() < 300
