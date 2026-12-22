"""`cs2` command line."""

import argparse
import sys
import time
from collections import Counter
from pathlib import Path

from cs2ingest import config
from cs2ingest.check import REPORT_FILE, CheckResult, run_check
from cs2ingest.ingest import Result, Status, run_ingest
from cs2ingest.scoreboard import STATS

# Differences listed on screen; the report has them all.
MAX_LISTED = 25


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cs2", description="CS2 demo platform")
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest", help="parse demos into data/matches/")
    ingest.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="demo files or folders (default: CS2_DEMO_DIR, else demos/)",
    )
    commands.add_parser(
        "check", help=f"compare event stats with the game's scoreboard, write data/{REPORT_FILE}"
    )
    args = parser.parse_args(argv)
    if args.command == "ingest":
        return _ingest(args.paths or [config.demo_dir()])
    if args.command == "check":
        return _check()
    return 2


def _check() -> int:
    data_dir = config.data_dir()
    result = run_check(data_dir, config.current_versions())
    print(_check_summary(result, data_dir / REPORT_FILE))
    return 1 if len(result.differences) else 0


def _check_summary(result: CheckResult, report_path: Path) -> str:
    report, diffs = result.report, result.differences
    lines = [
        f"check -> {report_path}",
        f"{report['match_id'].nunique()} matches, "
        f"{report[['match_id', 'steamid']].drop_duplicates().shape[0]} players: "
        f"{len(diffs)} differences",
    ]
    if len(diffs):
        per_stat = diffs.groupby("stat").agg(rows=("stat", "size"), matches=("match_id", "nunique"))
        for stat in STATS:
            if stat in per_stat.index:
                row = per_stat.loc[stat]
                lines.append(f"  {stat:<15} {row['rows']} in {row['matches']} matches")
        lines.append("")
        lines.append(
            f"{'demo':<16} {'player':<20} {'stat':<15} {'ours':>6} {'game':>6} {'diff':>5}"
        )
        for row in diffs.head(MAX_LISTED).itertuples():
            lines.append(
                f"{row.demo:<16} {str(row.name)[:20]:<20} {row.stat:<15} "
                f"{row.ours:>6} {row.game:>6} {row.difference:>+5}"
            )
        if len(diffs) > MAX_LISTED:
            lines.append(f"... and {len(diffs) - MAX_LISTED} more in the report")
    for name, reason in result.skipped:
        lines.append(f"skipped {name[:12]}: {reason}")
    return "\n".join(lines)


def _ingest(paths: list[Path]) -> int:
    versions = config.current_versions()
    data_dir = config.data_dir()
    print(f"ingest -> {data_dir} (demoparser2 {versions.parser}, schema {versions.schema})")
    start = time.perf_counter()
    results = run_ingest(paths, data_dir, versions, on_result=_print_result)
    print(_summary(results, time.perf_counter() - start))
    return 1 if any(r.status is Status.FAIL for r in results) else 0


def _print_result(result: Result) -> None:
    match = result.match_id[:12] if result.match_id else "-" * 12
    stats = [f"{result.seconds:.1f}s"]
    if result.peak_memory_mb is not None:
        stats.append(f"peak {result.peak_memory_mb / 1024:.2f} GB")
    if result.max_ground_speed is not None:
        stats.append(f"max ground speed {result.max_ground_speed:.0f}")
    print(f"{result.path.name:<24} {match}  {result.describe()}  ({', '.join(stats)})", flush=True)


def _summary(results: list[Result], seconds: float) -> str:
    counts = Counter(r.status for r in results)
    parts = ", ".join(
        f"{counts[status]} {label}"
        for status, label in [
            (Status.OK, "ok"),
            (Status.SKIPPED, "skipped"),
            (Status.DUPLICATE, "duplicate"),
            (Status.FAIL, "failed"),
        ]
    )
    return f"{len(results)} demos: {parts} in {seconds:.0f}s"


if __name__ == "__main__":
    sys.exit(main())
