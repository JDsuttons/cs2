"""Checks across the demo sample (sample_demos.txt, docs/decisions.md 9).

Opt-in, as each demo takes 12 to 50 seconds to parse (about 7 minutes for the
sample): `uv run pytest -m sample`.
"""

import os
from pathlib import Path

import pandas as pd
import pytest

from conftest import REPO_ROOT
from cs2ingest.build import build_match
from cs2ingest.parse import parse_demo
from cs2ingest.scoreboard import compare, stats_from_events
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

    _check_ticket_04_tables(output, n)
    _check_scoreboard(output)


def _check_scoreboard(output) -> None:
    """Ticket 05: every player's six stats equal the game's totals."""
    game = output.tables["scoreboard"]
    ours = stats_from_events(
        output.tables["kills"], output.tables["damage"], until_tick=int(game["tick"].max())
    )
    report = compare(game, ours)
    diffs = report[report["difference"] != 0]
    assert diffs.empty, diffs.to_string()


def _check_ticket_04_tables(output, n: int) -> None:
    ticks = output.tables["ticks"]
    assert sorted(ticks["round"].unique()) == list(range(1, n + 1))
    assert ticks["is_alive"].all()

    economy = output.tables["economy"]
    assert set(economy.groupby("round")["phase"].nunique()) == {2}
    assert economy["round"].nunique() == n
    assert economy["buy_type"].notna().all()

    throws = output.tables["grenade_throws"]
    exploding = throws[throws["grenade"].isin(["smoke", "flash", "he", "decoy"])]
    linked = exploding["detonation"].notna().mean()
    assert linked > 0.95, f"only {linked:.0%} of grenades linked to a detonation"

    # A shot lacks the shooter's state only when the event names no shooter, or the
    # shooter is dead in the tick data: shot on their death tick, or after it while
    # controlling a bot (they die twice that round; g048-INF and g056-NUKE).
    shots = output.tables["shots"]
    kills = output.tables["kills"]
    first_death = kills.groupby(["user_steamid", "round"])["tick"].min().to_dict()
    missing = shots[shots["user_yaw"].isna()]
    unexplained = [
        (row.tick, row.user_steamid)
        for row in missing.itertuples()
        if not pd.isna(row.user_steamid)
        and row.tick < first_death.get((row.user_steamid, row.round), float("inf"))
    ]
    assert not unexplained, unexplained[:5]

    coverage = output.meta["input_coverage"]["fields"]
    assert all(f["non_null"] > 0.99 for f in coverage.values()), coverage
