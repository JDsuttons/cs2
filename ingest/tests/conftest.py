from pathlib import Path

import pytest

from cs2ingest.config import Versions
from cs2ingest.parse import ParsedDemo

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DEMO = REPO_ROOT / "demos" / "g011-ANC.dem"

VERSIONS = Versions(parser="0.42.2", schema=3)


def fake_header(path: Path) -> dict[str, str]:
    return {
        "map_name": "de_test",
        "server_name": "test server",
        "network_protocol": "14000",
        "patch_version": "14074",
        "demo_version_name": "valve_demo_2",
        "client_name": "SourceTV Demo",
    }


def fake_parse(path: Path) -> ParsedDemo:
    """A 15-round match shaped like g011-ANC, with fake_header's header."""
    from synthetic import regulation_winners, synthetic_match

    winners = regulation_winners(set(range(1, 7)) | set(range(8, 12)), 15)
    return synthetic_match(winners, header=fake_header(path))


def write_demo(folder: Path, name: str, content: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(content)
    return path


@pytest.fixture
def demos(tmp_path: Path) -> Path:
    return tmp_path / "demos"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def fixture_demo() -> Path:
    if not FIXTURE_DEMO.is_file():
        pytest.skip(f"fixture demo not found at {FIXTURE_DEMO}; put g011-ANC.dem in demos/")
    return FIXTURE_DEMO
