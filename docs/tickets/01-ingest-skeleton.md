# 01 Ingest skeleton and match identity

Blocked by: nothing

## Do

- Create a `uv` workspace at the repo root (`pyproject.toml`) with a member package `ingest/` named `cs2ingest`. Python 3.12. Pin `demoparser2` to an exact version, starting at 0.42.2 (the version these docs were checked with). Add `pandas`, `pyarrow`, `duckdb`; `pytest` and `ruff` as dev dependencies.
- A CLI, `uv run cs2 ingest [PATH ...]`, taking demo files or folders (default `CS2_DEMO_DIR`, else `demos/`).
- For each demo: hash it (SHA-256, streamed), skip it if `data/matches/<hash>/meta.json` exists with the same parser and schema version, otherwise write `meta.json` (see `docs/data-capture.md`) and, for now, a `header.parquet`.
- Write into a temporary folder and rename on success, so a failed demo leaves nothing half-written. Log failures to `data/ingest-errors.jsonl` and carry on.
- Print one line per demo (`ok`, `skipped`, `duplicate of <file>`, `FAIL <reason>`) and a summary.
- Add `data/` to `.gitignore`.

## Done when

- `uv run cs2 ingest` over `demos/` produces 79 match folders and reports `g054-ANC.dem` (or `g053-DD2.dem`, whichever comes second) as a duplicate.
- Running it again skips everything.
- `uv run pytest` and `uv run ruff check` pass; tests cover hashing, skip and duplicate logic without needing a demo.
