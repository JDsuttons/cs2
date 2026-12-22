"""Ingest demos into data/matches/<match_id>/.

Each demo is hashed, then either skipped (already ingested with the same parser and
schema version), reported as a duplicate (same bytes as another demo), or parsed and
written. Files are written into a temporary folder that is renamed into place only
when everything succeeded, so a failed demo leaves nothing half-written.
"""

import json
import shutil
import time
import traceback
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from cs2ingest.build import MatchOutput, build_match
from cs2ingest.config import PARSER_PACKAGE, Versions
from cs2ingest.hashing import sha256_file
from cs2ingest.memory import PeakMemory
from cs2ingest.parse import ParsedDemo, parse_demo

DEMO_SUFFIX = ".dem"
META_FILE = "meta.json"
ERRORS_FILE = "ingest-errors.jsonl"
TMP_PREFIX = ".tmp-"
OLD_PREFIX = ".old-"

# Header fields copied into meta.json (docs/data-capture.md). header.parquet keeps all.
META_HEADER_FIELDS = (
    "map_name",
    "server_name",
    "network_protocol",
    "demo_version_name",
    "patch_version",
)

DemoParse = Callable[[Path], ParsedDemo]


class Status(StrEnum):
    OK = "ok"
    SKIPPED = "skipped"
    DUPLICATE = "duplicate"
    FAIL = "FAIL"


@dataclass(frozen=True)
class Result:
    path: Path
    status: Status
    match_id: str | None = None
    # File name of the earlier copy for DUPLICATE, the reason for FAIL.
    detail: str | None = None
    seconds: float = 0.0
    # For OK: peak process memory while the demo was parsed and written, and the fastest
    # ground speed in it (a sanity check, see cs2ingest.ticks).
    peak_memory_mb: float | None = None
    max_ground_speed: float | None = None

    def describe(self) -> str:
        if self.status is Status.DUPLICATE:
            return f"duplicate of {self.detail}"
        if self.status is Status.FAIL:
            return f"FAIL {self.detail}"
        return str(self.status)


@dataclass(frozen=True)
class Decision:
    status: Status
    detail: str | None = None


def collect_demos(paths: Iterable[Path]) -> tuple[list[Path], list[Path]]:
    """Expand files and folders into demo files, in a stable order.

    Folders are searched recursively and sorted by path. Returns (demos, missing).
    """
    demos: list[Path] = []
    missing: list[Path] = []
    seen: set[Path] = set()
    for path in paths:
        if path.is_dir():
            found = sorted(
                (p for p in path.rglob("*") if p.is_file() and p.suffix.lower() == DEMO_SUFFIX),
                key=lambda p: p.relative_to(path).as_posix().lower(),
            )
        elif path.is_file():
            found = [path]
        else:
            missing.append(path)
            continue
        for demo in found:
            key = demo.resolve()
            if key not in seen:
                seen.add(key)
                demos.append(demo)
    return demos, missing


def decide(
    path: Path,
    match_id: str,
    seen_this_run: dict[str, Path],
    existing_meta: dict | None,
    versions: Versions,
) -> Decision:
    """Decide what to do with a hashed demo. Pure: touches no files."""
    if match_id in seen_this_run:
        return Decision(Status.DUPLICATE, seen_this_run[match_id].name)
    if existing_meta is not None and _same_versions(existing_meta, versions):
        stored_name = existing_meta.get("demo", {}).get("file_name")
        if stored_name and stored_name != path.name:
            return Decision(Status.DUPLICATE, stored_name)
        return Decision(Status.SKIPPED)
    return Decision(Status.OK)


def _same_versions(meta: dict, versions: Versions) -> bool:
    return (
        meta.get("parser_version") == versions.parser
        and meta.get("schema_version") == versions.schema
    )


def load_meta(match_dir: Path) -> dict | None:
    meta_path = match_dir / META_FILE
    if not meta_path.is_file():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # Unreadable meta: treat as not ingested, so it is rewritten.


def build_meta(
    path: Path,
    match_id: str,
    versions: Versions,
    header: dict[str, str],
    output: MatchOutput,
    ingested_at: datetime,
    ingest_stats: dict | None = None,
) -> dict:
    return {
        "match_id": match_id,
        "schema_version": versions.schema,
        "parser": PARSER_PACKAGE,
        "parser_version": versions.parser,
        "ingested_at": ingested_at.isoformat().replace("+00:00", "Z"),
        "demo": {
            "file_name": path.name,
            "size_bytes": path.stat().st_size,
            "sha256": match_id,
        },
        "header": {field: header.get(field) for field in META_HEADER_FIELDS},
        "live_window": None,
        "round_count": None,
        "input_coverage": None,
        **output.meta,
        # Seconds to parse and build, and peak process memory, up to writing meta.json.
        "ingest_stats": ingest_stats,
        "row_counts": {name: len(df) for name, df in output.tables.items()},
    }


def write_match(
    path: Path,
    match_id: str,
    matches_dir: Path,
    versions: Versions,
    parse: DemoParse,
) -> dict:
    """Parse one demo and write its match folder atomically. Returns its meta.json."""
    tmp = matches_dir / f"{TMP_PREFIX}{match_id}"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    try:
        with PeakMemory() as memory:
            start = time.perf_counter()
            parsed = parse(path)
            header = parsed.header
            output = build_match(parsed, match_id)
            del parsed  # the raw tick table is the largest object: free it before writing
            for name, df in output.tables.items():
                df.to_parquet(tmp / f"{name}.parquet", index=False, compression="zstd")
            stats = {
                "seconds": round(time.perf_counter() - start, 1),
                "peak_memory_mb": round(memory.peak_mb),
            }
        meta = build_meta(path, match_id, versions, header, output, datetime.now(UTC), stats)
        # meta.json last: its presence marks a complete folder.
        (tmp / META_FILE).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        _move_into_place(tmp, matches_dir / match_id)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return meta


def _move_into_place(tmp: Path, final: Path) -> None:
    if not final.exists():
        tmp.rename(final)
        return
    # Re-ingest: move the old folder aside first, as a folder cannot be renamed
    # over a non-empty one on Windows.
    old = final.with_name(f"{OLD_PREFIX}{final.name}")
    if old.exists():
        shutil.rmtree(old)
    final.rename(old)
    try:
        tmp.rename(final)
    except BaseException:
        old.rename(final)
        raise
    shutil.rmtree(old, ignore_errors=True)


def clean_interrupted(matches_dir: Path) -> None:
    """Remove leftovers of a run that was killed part-way through."""
    if not matches_dir.is_dir():
        return
    for entry in matches_dir.iterdir():
        if not entry.is_dir():
            continue
        if entry.name.startswith(TMP_PREFIX):
            shutil.rmtree(entry, ignore_errors=True)
        elif entry.name.startswith(OLD_PREFIX):
            final = entry.with_name(entry.name.removeprefix(OLD_PREFIX))
            if final.exists():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.rename(final)  # Killed between the two renames: restore.


def log_error(
    errors_path: Path, path: Path, match_id: str | None, exc: BaseException, versions: Versions
) -> None:
    errors_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "time": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "file": str(path),
        "match_id": match_id,
        "parser_version": versions.parser,
        "schema_version": versions.schema,
        "error": type(exc).__name__,
        "message": str(exc),
        "traceback": "".join(traceback.format_exception(exc)),
    }
    with errors_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def run_ingest(
    paths: Iterable[Path],
    data_dir: Path,
    versions: Versions,
    *,
    parse: DemoParse = parse_demo,
    on_result: Callable[[Result], None] | None = None,
) -> list[Result]:
    """Ingest every demo under `paths` into `data_dir`. Never stops on a bad demo."""
    matches_dir = data_dir / "matches"
    errors_path = data_dir / ERRORS_FILE
    clean_interrupted(matches_dir)

    demos, missing = collect_demos(paths)
    results: list[Result] = []

    def report(result: Result) -> None:
        results.append(result)
        if on_result:
            on_result(result)

    for path in missing:
        exc = FileNotFoundError(f"not found: {path}")
        log_error(errors_path, path, None, exc, versions)
        report(Result(path, Status.FAIL, detail=str(exc)))

    seen_this_run: dict[str, Path] = {}
    for path in demos:
        start = time.perf_counter()
        match_id: str | None = None
        try:
            match_id = sha256_file(path)
            decision = decide(
                path, match_id, seen_this_run, load_meta(matches_dir / match_id), versions
            )
            seen_this_run.setdefault(match_id, path)
            meta = {}
            if decision.status is Status.OK:
                meta = write_match(path, match_id, matches_dir, versions, parse)
            speed = meta.get("checks", {}).get("ground_speed", {})
            result = Result(
                path,
                decision.status,
                match_id,
                decision.detail,
                time.perf_counter() - start,
                peak_memory_mb=(meta.get("ingest_stats") or {}).get("peak_memory_mb"),
                max_ground_speed=speed.get("max_ground_speed"),
            )
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as exc:  # Rust parser panics are BaseException, not Exception.
            log_error(errors_path, path, match_id, exc, versions)
            reason = f"{type(exc).__name__}: {exc}".splitlines()[0]
            result = Result(path, Status.FAIL, match_id, reason, time.perf_counter() - start)
        report(result)
    return results
