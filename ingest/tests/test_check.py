import json
from pathlib import Path

import pandas as pd
import pytest

from conftest import VERSIONS, fake_parse, write_demo
from cs2ingest import cli
from cs2ingest.check import REPORT_COLUMNS, REPORT_FILE, run_check
from cs2ingest.ingest import run_ingest
from cs2ingest.scoreboard import STATS


@pytest.fixture
def ingested(demos: Path, data: Path) -> list[Path]:
    write_demo(demos, "g001-DD2.dem", b"demo one")
    write_demo(demos, "g002-ANC.dem", b"demo two")
    results = run_ingest([demos], data, VERSIONS, parse=fake_parse)
    return [data / "matches" / r.match_id for r in results]


def bump_game_stat(folder: Path, field: str, by: int) -> str:
    """Raise one player's scoreboard total; returns their steamid."""
    path = folder / "scoreboard.parquet"
    game = pd.read_parquet(path)
    game.loc[0, field] += by
    game.to_parquet(path, index=False)
    return game.loc[0, "steamid"]


def test_matching_stats_give_zero_differences(ingested: list[Path], data: Path) -> None:
    result = run_check(data, VERSIONS)

    report = pd.read_csv(data / REPORT_FILE, dtype={"steamid": str})
    assert list(report.columns) == REPORT_COLUMNS
    # 2 matches x 10 players x 6 stats.
    assert len(report) == len(result.report) == 2 * 10 * len(STATS)
    assert set(report["demo"]) == {"g001-DD2.dem", "g002-ANC.dem"}
    assert (report["difference"] == 0).all()
    assert result.differences.empty
    assert result.skipped == []


def test_a_difference_is_reported(ingested: list[Path], data: Path) -> None:
    steamid = bump_game_stat(ingested[0], "kills_total", 2)
    result = run_check(data, VERSIONS)

    [row] = result.differences.to_dict("records")
    assert (row["steamid"], row["stat"], row["ours"], row["game"], row["difference"]) == (
        steamid,
        "kills",
        0,
        2,
        -2,
    )


def test_matches_from_another_schema_are_skipped(ingested: list[Path], data: Path) -> None:
    meta_path = ingested[0] / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["schema_version"] = VERSIONS.schema - 1
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    result = run_check(data, VERSIONS)
    assert result.report["match_id"].nunique() == 1
    assert result.skipped == [(ingested[0].name, "schema 4, not 5: re-ingest")]


def test_cli_lists_differences_and_exits_1(
    ingested: list[Path],
    data: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.setenv("CS2_DATA_DIR", str(data))
    monkeypatch.setattr(cli.config, "current_versions", lambda: VERSIONS)
    assert cli.main(["check"]) == 0
    assert "2 matches, 20 players: 0 differences" in capsys.readouterr().out

    bump_game_stat(ingested[1], "damage_total", 7)
    assert cli.main(["check"]) == 1
    out = capsys.readouterr().out
    assert "1 differences" in out
    assert "damage          1 in 1 matches" in out
    assert "-7" in out
