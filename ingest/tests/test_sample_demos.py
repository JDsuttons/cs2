"""Checks across the demo sample (sample_demos.txt, docs/decisions.md 9).

Opt-in, as each demo takes a few seconds to parse: `uv run pytest -m sample`.
"""

import os
from pathlib import Path

import pytest

from conftest import REPO_ROOT
from cs2ingest.build import build_match
from cs2ingest.parse import parse_demo
from synthetic import regulation_and_overtime_swaps

pytestmark = pytest.mark.sample

SAMPLE_FILE = Path(__file__).with_name("sample_demos.txt")

# What demoparser2 0.42.2 returned as team_rounds_total (T, CT) at the last live round_end
# for the two demos whose score was blank in the old Node CSVs. The blanks were the old
# tool's bug, not missing data.
PARSER_SCORE_FOR_OLD_BLANKS = {
    "g048-INF.dem": (4, 13),
    "g056-NUKE.dem": (13, 10),
}


def sample_names() -> list[str]:
    names = []
    for line in SAMPLE_FILE.read_text(encoding="utf-8").splitlines():
        name = line.split("#", 1)[0].strip()
        if name:
            names.append(name)
    return names


def demo_dir() -> Path:
    configured = os.environ.get("CS2_DEMO_DIR")
    return Path(configured) if configured else REPO_ROOT / "demos"


@pytest.mark.parametrize("name", sample_names())
def test_rounds_agree_with_parser_score(name: str) -> None:
    path = demo_dir() / name
    if not path.is_file():
        pytest.skip(f"{name} not found in {demo_dir()}")
    output = build_match(parse_demo(path), "sample")
    rounds = output.tables["rounds"]
    score = output.meta["final_score"]
    n = len(rounds)

    assert rounds["round"].tolist() == list(range(1, n + 1))
    parser_t = score["T"]["parser_team_rounds_total"]
    parser_ct = score["CT"]["parser_team_rounds_total"]
    assert parser_t is not None and parser_ct is not None, "parser returned no score"
    assert n == parser_t + parser_ct
    assert (score["T"]["rounds_won"], score["CT"]["rounds_won"]) == (parser_t, parser_ct)
    if name in PARSER_SCORE_FOR_OLD_BLANKS:
        assert (parser_t, parser_ct) == PARSER_SCORE_FOR_OLD_BLANKS[name]

    kills = output.tables["kills"]
    assert kills["weapon"].notna().all() and (kills["weapon"] != "").all()

    # Sides swap at halftime and mid-overtime only (checked by eye on g009-MIR, 36 rounds).
    on_ct = rounds["ct_team_clan_name"].tolist()
    swaps = {r for r in range(1, n) if on_ct[r - 1] != on_ct[r]}
    assert swaps == {s for s in regulation_and_overtime_swaps(n) if s < n}
