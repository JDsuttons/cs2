"""`cs2` command line."""

import argparse
import sys
import time
from collections import Counter
from pathlib import Path

from cs2ingest import config
from cs2ingest.ingest import Result, Status, run_ingest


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
    args = parser.parse_args(argv)
    if args.command == "ingest":
        return _ingest(args.paths or [config.demo_dir()])
    return 2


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
