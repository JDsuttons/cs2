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
    from cs2ingest.scoreboard import compare, stats_from_events

    _, folder = ingested
    kills = pd.read_parquet(folder / "kills.parquet")
    damage = pd.read_parquet(folder / "damage.parquet")
    game = pd.read_parquet(folder / "scoreboard.parquet")
    report = compare(game, stats_from_events(kills, damage))

    assert len(game) == 10
    exact = report[report["stat"] != "utility_damage"]
    assert (exact["difference"] == 0).all(), exact[exact["difference"] != 0].to_string()
    # Known gap: utility damage is up to 1 point high for some players; ticket 05 fixes it.
    utility = report[report["stat"] == "utility_damage"]
    assert utility["difference"].abs().max() <= 1, utility.to_string()
