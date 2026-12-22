"""`cs2 check`: every ingested match's event stats against the game's scoreboard.

The game's `*_total` fields at the last live round_end (scoreboard.parquet) are the ground
truth (CLAUDE.md). The stats are rebuilt from kills.parquet and damage.parquet with
cs2ingest.scoreboard, and every player's six stats go into data/check-report.csv.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from cs2ingest.config import Versions
from cs2ingest.ingest import META_FILE
from cs2ingest.scoreboard import compare, stats_from_events

REPORT_FILE = "check-report.csv"
REPORT_COLUMNS = ["match_id", "demo", "steamid", "name", "stat", "ours", "game", "difference"]
TABLES = ("kills", "damage", "scoreboard")


@dataclass
class CheckResult:
    report: pd.DataFrame
    # (match folder name, reason) for each match not checked.
    skipped: list[tuple[str, str]] = field(default_factory=list)

    @property
    def differences(self) -> pd.DataFrame:
        return self.report[self.report["difference"].fillna(0) != 0]


def check_match(folder: Path) -> pd.DataFrame:
    """REPORT_COLUMNS for one match folder: one row per player per stat."""
    meta = json.loads((folder / META_FILE).read_text(encoding="utf-8"))
    kills, damage, game = (pd.read_parquet(folder / f"{name}.parquet") for name in TABLES)
    until = int(game["tick"].max()) if len(game) else None
    report = compare(game, stats_from_events(kills, damage, until_tick=until))
    report.insert(0, "demo", meta["demo"]["file_name"])
    report.insert(0, "match_id", meta["match_id"])
    return report[REPORT_COLUMNS]


def run_check(data_dir: Path, versions: Versions) -> CheckResult:
    """Check every match in data_dir/matches and write data_dir/check-report.csv.

    Matches ingested with another schema version are skipped: their tables may predate a
    recipe fix, so re-ingest them first.
    """
    matches_dir = data_dir / "matches"
    folders = (
        sorted(
            (p for p in matches_dir.iterdir() if p.is_dir() and not p.name.startswith(".")),
            key=lambda p: p.name,
        )
        if matches_dir.is_dir()
        else []
    )
    reports, skipped = [], []
    for folder in folders:
        meta_path = folder / META_FILE
        if not meta_path.is_file():
            skipped.append((folder.name, "no meta.json"))
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("schema_version") != versions.schema:
            skipped.append(
                (
                    folder.name,
                    f"schema {meta.get('schema_version')}, not {versions.schema}: re-ingest",
                )
            )
            continue
        missing = [name for name in TABLES if not (folder / f"{name}.parquet").is_file()]
        if missing:
            skipped.append((folder.name, f"missing {', '.join(missing)}"))
            continue
        reports.append(check_match(folder))
    report = (
        pd.concat(reports, ignore_index=True)
        if reports
        else pd.DataFrame({c: pd.Series(dtype="object") for c in REPORT_COLUMNS})
    )
    report = report.sort_values(["demo", "steamid", "stat"], kind="stable").reset_index(drop=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    report.to_csv(data_dir / REPORT_FILE, index=False, encoding="utf-8")
    return CheckResult(report=report, skipped=skipped)
