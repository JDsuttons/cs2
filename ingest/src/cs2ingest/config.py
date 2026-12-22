"""Paths and versions shared by the ingest pipeline."""

import os
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

# Bump when the files written for a match change shape or meaning. A match ingested
# under another schema version is re-ingested.
SCHEMA_VERSION = 2

PARSER_PACKAGE = "demoparser2"


@dataclass(frozen=True)
class Versions:
    parser: str
    schema: int


def current_versions() -> Versions:
    return Versions(parser=version(PARSER_PACKAGE), schema=SCHEMA_VERSION)


def demo_dir() -> Path:
    return Path(os.environ.get("CS2_DEMO_DIR") or "demos")


def data_dir() -> Path:
    return Path(os.environ.get("CS2_DATA_DIR") or "data")
