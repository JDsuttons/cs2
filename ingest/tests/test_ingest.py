import json
from functools import partial
from pathlib import Path

import pandas as pd
import pytest

from conftest import VERSIONS, fake_header, fake_parse, write_demo
from cs2ingest import cli
from cs2ingest.config import Versions
from cs2ingest.hashing import sha256_file
from cs2ingest.ingest import (
    ERRORS_FILE,
    Status,
    clean_interrupted,
    collect_demos,
    run_ingest,
)
from cs2ingest.parse import ParsedDemo


def ingest(demos: Path, data: Path, versions: Versions = VERSIONS, parse=fake_parse):
    return run_ingest([demos], data, versions, parse=parse)


def statuses(results) -> list[tuple[str, Status, str | None]]:
    return [(r.path.name, r.status, r.detail) for r in results]


def match_folders(data: Path) -> list[str]:
    return sorted(p.name for p in (data / "matches").iterdir())


def test_new_demo_writes_meta_and_header(demos: Path, data: Path) -> None:
    path = write_demo(demos, "g001-DD2.dem", b"demo one")
    [result] = ingest(demos, data)

    match_id = sha256_file(path)
    assert result.status is Status.OK
    assert result.match_id == match_id
    assert match_folders(data) == [match_id]

    folder = data / "matches" / match_id
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    assert meta["match_id"] == match_id
    assert meta["parser"] == "demoparser2"
    assert meta["parser_version"] == "0.42.2"
    assert meta["schema_version"] == 4
    assert meta["ingested_at"].endswith("Z")
    assert meta["demo"] == {"file_name": "g001-DD2.dem", "size_bytes": 8, "sha256": match_id}
    assert meta["header"] == {
        "map_name": "de_test",
        "server_name": "test server",
        "network_protocol": "14000",
        "demo_version_name": "valve_demo_2",
        "patch_version": "14074",
    }
    assert meta["row_counts"] == {
        "header": 1,
        "rounds": 15,
        **dict.fromkeys(["kills", "damage", "shots", "blinds", "utility", "bomb", "items"], 0),
        "scoreboard": 10,
        # Synthetic ticks: 10 players at freeze end and round end of 15 live rounds.
        "ticks": 300,
        "grenades": 0,
        "grenade_throws": 0,
        "economy": 300,
    }
    assert meta["round_count"] == 15
    assert meta["live_window"]["end_source"] == "cs_win_panel_match"
    assert meta["final_score"]["T"] == {
        "team_clan_name": "team_alpha",
        "rounds_won": 13,
        "parser_team_rounds_total": 13,
    }

    rounds = pd.read_parquet(folder / "rounds.parquet")
    assert rounds["match_id"].unique().tolist() == [match_id]
    assert rounds["round"].tolist() == list(range(1, 16))

    header = pd.read_parquet(folder / "header.parquet")
    assert header.to_dict("records") == [{"match_id": match_id, **fake_header(path)}]


def test_rerun_skips_everything(demos: Path, data: Path) -> None:
    write_demo(demos, "g001-DD2.dem", b"demo one")
    write_demo(demos, "g002-MIR.dem", b"demo two")
    ingest(demos, data)
    meta_before = {
        p.name: (p / "meta.json").read_text(encoding="utf-8") for p in (data / "matches").iterdir()
    }

    def must_not_parse(path: Path) -> ParsedDemo:
        raise AssertionError("skipped demos must not be parsed")

    results = ingest(demos, data, parse=must_not_parse)

    assert [r.status for r in results] == [Status.SKIPPED, Status.SKIPPED]
    meta_after = {
        p.name: (p / "meta.json").read_text(encoding="utf-8") for p in (data / "matches").iterdir()
    }
    assert meta_after == meta_before


def test_same_file_twice_in_a_run_is_a_duplicate(demos: Path, data: Path) -> None:
    write_demo(demos, "g053-DD2.dem", b"dust2 match")
    write_demo(demos, "g054-ANC.dem", b"dust2 match")
    write_demo(demos, "g055-MIR.dem", b"mirage match")

    results = ingest(demos, data)

    assert statuses(results) == [
        ("g053-DD2.dem", Status.OK, None),
        ("g054-ANC.dem", Status.DUPLICATE, "g053-DD2.dem"),
        ("g055-MIR.dem", Status.OK, None),
    ]
    assert results[1].describe() == "duplicate of g053-DD2.dem"
    assert len(match_folders(data)) == 2


def test_duplicate_is_still_reported_on_rerun(demos: Path, data: Path) -> None:
    write_demo(demos, "g053-DD2.dem", b"dust2 match")
    write_demo(demos, "g054-ANC.dem", b"dust2 match")
    ingest(demos, data)

    results = ingest(demos, data)

    assert statuses(results) == [
        ("g053-DD2.dem", Status.SKIPPED, None),
        ("g054-ANC.dem", Status.DUPLICATE, "g053-DD2.dem"),
    ]


def test_duplicate_of_a_demo_ingested_in_an_earlier_run(demos: Path, data: Path) -> None:
    first = write_demo(demos, "g053-DD2.dem", b"dust2 match")
    ingest(demos, data)
    first.unlink()
    write_demo(demos, "g054-ANC.dem", b"dust2 match")

    assert statuses(ingest(demos, data)) == [("g054-ANC.dem", Status.DUPLICATE, "g053-DD2.dem")]


def test_new_parser_version_reingests_and_replaces_folder(demos: Path, data: Path) -> None:
    path = write_demo(demos, "g001-DD2.dem", b"demo one")
    ingest(demos, data)
    folder = data / "matches" / sha256_file(path)
    (folder / "stale.parquet").write_bytes(b"from the old version")

    [result] = ingest(demos, data, versions=Versions("0.43.0", 4))

    assert result.status is Status.OK
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    assert meta["parser_version"] == "0.43.0"
    assert not (folder / "stale.parquet").exists()
    assert match_folders(data) == [folder.name]


def test_failed_demo_leaves_nothing_and_run_carries_on(demos: Path, data: Path) -> None:
    write_demo(demos, "g001-BAD.dem", b"broken")
    good = write_demo(demos, "g002-MIR.dem", b"fine")

    def parse_or_fail(path: Path) -> ParsedDemo:
        if path.name == "g001-BAD.dem":
            raise ValueError("Source2DemoParseError: demo is truncated")
        return fake_parse(path)

    results = ingest(demos, data, parse=parse_or_fail)

    assert [r.status for r in results] == [Status.FAIL, Status.OK]
    assert results[0].describe() == "FAIL ValueError: Source2DemoParseError: demo is truncated"
    assert match_folders(data) == [sha256_file(good)]

    [error] = [
        json.loads(line) for line in (data / ERRORS_FILE).read_text(encoding="utf-8").splitlines()
    ]
    assert error["file"].endswith("g001-BAD.dem")
    assert error["match_id"] == results[0].match_id
    assert error["error"] == "ValueError"
    assert error["parser_version"] == "0.42.2"
    assert "Traceback" in error["traceback"]


def test_failed_reingest_keeps_the_old_folder(demos: Path, data: Path) -> None:
    path = write_demo(demos, "g001-DD2.dem", b"demo one")
    ingest(demos, data)

    def boom(path: Path) -> ParsedDemo:
        raise RuntimeError("parser broke")

    [result] = ingest(demos, data, versions=Versions("0.43.0", 4), parse=boom)

    assert result.status is Status.FAIL
    folder = data / "matches" / sha256_file(path)
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    assert meta["parser_version"] == "0.42.2"
    assert match_folders(data) == [folder.name]


def test_panics_from_the_parser_are_caught(demos: Path, data: Path) -> None:
    write_demo(demos, "g001-BAD.dem", b"broken")

    class PanicException(BaseException):  # what pyo3 raises on a Rust panic
        pass

    def panic(path: Path) -> ParsedDemo:
        raise PanicException("index out of bounds")

    [result] = ingest(demos, data, parse=panic)
    assert result.status is Status.FAIL


def test_keyboard_interrupt_is_not_swallowed(demos: Path, data: Path) -> None:
    write_demo(demos, "g001-DD2.dem", b"demo one")

    def interrupt(path: Path) -> ParsedDemo:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        ingest(demos, data, parse=interrupt)
    assert match_folders(data) == []


def test_missing_path_is_reported_and_logged(tmp_path: Path, data: Path) -> None:
    missing = tmp_path / "nope.dem"
    [result] = run_ingest([missing], data, VERSIONS, parse=fake_parse)
    assert result.status is Status.FAIL
    assert (data / ERRORS_FILE).is_file()


def test_leftovers_of_an_interrupted_run_are_cleaned(data: Path) -> None:
    matches = data / "matches"
    (matches / ".tmp-abc").mkdir(parents=True)
    (matches / ".tmp-abc" / "header.parquet").write_bytes(b"half")
    (matches / "def").mkdir()
    (matches / ".old-def").mkdir()
    (matches / ".old-ghi").mkdir()  # killed between renames: the only copy
    (matches / ".old-ghi" / "meta.json").write_text("{}", encoding="utf-8")

    clean_interrupted(matches)

    assert match_folders(data) == ["def", "ghi"]
    assert (matches / "ghi" / "meta.json").is_file()


def test_collect_demos_sorts_recurses_and_ignores_other_files(tmp_path: Path) -> None:
    root = tmp_path / "demos"
    write_demo(root, "g002.dem", b"2")
    write_demo(root, "g001.DEM", b"1")
    write_demo(root, "notes.txt", b"x")
    write_demo(root / "sub", "g003.dem", b"3")
    single = write_demo(tmp_path, "extra.dem", b"4")

    found, missing = collect_demos([root, single, root / "g002.dem", tmp_path / "gone"])

    assert [p.name for p in found] == ["g001.DEM", "g002.dem", "g003.dem", "extra.dem"]
    assert missing == [tmp_path / "gone"]


def test_cli_prints_a_line_per_demo_and_a_summary(
    demos: Path, data: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    write_demo(demos, "g053-DD2.dem", b"dust2 match")
    write_demo(demos, "g054-ANC.dem", b"dust2 match")
    monkeypatch.setenv("CS2_DEMO_DIR", str(demos))
    monkeypatch.setenv("CS2_DATA_DIR", str(data))
    monkeypatch.setattr(cli, "run_ingest", partial(run_ingest, parse=fake_parse))

    assert cli.main(["ingest"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "g053-DD2.dem" in out[1] and out[1].split()[2] == "ok"
    assert "g054-ANC.dem" in out[2] and "duplicate of g053-DD2.dem" in out[2]
    assert out[3].startswith("2 demos: 1 ok, 0 skipped, 1 duplicate, 0 failed")

    assert cli.main(["ingest"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3].startswith("2 demos: 0 ok, 1 skipped, 1 duplicate, 0 failed")


def test_cli_exit_code_is_1_when_a_demo_fails(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("CS2_DATA_DIR", str(data))
    assert cli.main(["ingest", str(tmp_path / "missing.dem")]) == 1
    assert "FAIL" in capsys.readouterr().out
