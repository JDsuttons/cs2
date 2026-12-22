from pathlib import Path

from conftest import VERSIONS
from cs2ingest.config import Versions
from cs2ingest.ingest import Decision, Status, decide

HASH = "a" * 64


def meta(file_name: str = "g053-DD2.dem", parser: str = "0.42.2", schema: int = 3) -> dict:
    return {
        "parser_version": parser,
        "schema_version": schema,
        "demo": {"file_name": file_name},
    }


def test_new_demo_is_ingested() -> None:
    assert decide(Path("g001.dem"), HASH, {}, None, VERSIONS) == Decision(Status.OK)


def test_already_ingested_same_versions_is_skipped() -> None:
    result = decide(Path("g053-DD2.dem"), HASH, {}, meta(), VERSIONS)
    assert result == Decision(Status.SKIPPED)


def test_new_parser_version_is_reingested() -> None:
    result = decide(Path("g053-DD2.dem"), HASH, {}, meta(), Versions("0.43.0", 3))
    assert result == Decision(Status.OK)


def test_new_schema_version_is_reingested() -> None:
    result = decide(Path("g053-DD2.dem"), HASH, {}, meta(), Versions("0.42.2", 4))
    assert result == Decision(Status.OK)


def test_same_hash_earlier_in_run_is_duplicate() -> None:
    seen = {HASH: Path("demos/g053-DD2.dem")}
    result = decide(Path("g054-ANC.dem"), HASH, seen, None, VERSIONS)
    assert result == Decision(Status.DUPLICATE, "g053-DD2.dem")


def test_duplicate_in_run_wins_over_existing_meta() -> None:
    seen = {HASH: Path("demos/g053-DD2.dem")}
    result = decide(Path("g054-ANC.dem"), HASH, seen, meta(), VERSIONS)
    assert result == Decision(Status.DUPLICATE, "g053-DD2.dem")


def test_same_hash_stored_under_another_name_is_duplicate() -> None:
    result = decide(Path("g054-ANC.dem"), HASH, {}, meta("g053-DD2.dem"), VERSIONS)
    assert result == Decision(Status.DUPLICATE, "g053-DD2.dem")


def test_meta_without_file_name_is_skipped() -> None:
    result = decide(Path("g054-ANC.dem"), HASH, {}, meta(file_name=""), VERSIONS)
    assert result == Decision(Status.SKIPPED)
