"""Integration test on the fixture demo. Skipped when demos/g011-ANC.dem is absent."""

import json
from pathlib import Path

import pandas as pd

from cs2ingest.config import current_versions
from cs2ingest.ingest import Status, run_ingest


def test_fixture_demo_ingests(fixture_demo: Path, tmp_path: Path) -> None:
    data = tmp_path / "data"
    [result] = run_ingest([fixture_demo], data, current_versions())

    assert result.status is Status.OK, result.detail
    folder = data / "matches" / result.match_id
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    assert meta["parser_version"] == "0.42.2"
    assert meta["header"]["map_name"] == "de_ancient"
    assert meta["header"]["patch_version"] == "14074"
    header = pd.read_parquet(folder / "header.parquet")
    assert header.loc[0, "map_name"] == "de_ancient"
