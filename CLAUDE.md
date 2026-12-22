# CS2 demo platform

Turns Counter-Strike 2 demos (`.dem`) into a complete, match-labelled dataset, then into stats and a 2D round viewer. Built to go public later, so privacy and data-ownership rules apply from day one.

## Where things are

- `docs/plan.md`: target state, priorities and layout. Read before starting any ticket.
- `docs/tickets/`: the work, one file per ticket, each with `Blocked by` and `Done when`. Work one ticket at a time, in number order unless told otherwise.
- `docs/data-capture.md`: every table and field to capture, and the verified recipes. Read before touching ingest or stats code.
- `docs/stats.md`: the single definition of every stat.
- `docs/decisions.md`: why the stack and storage are what they are. Add a decision there when you make one.

## Stack

- **Ingest and analysis: Python** with `uv`, `demoparser2` pinned to an exact version, `pandas` + `pyarrow`, `duckdb`, `pytest`, `ruff`.
- **Viewer and web app: TypeScript** (Vite, React, Canvas), added in later tickets under `web/`.
- **Data contract between them:** Parquet files per match plus a DuckDB catalogue. Neither side imports the other's code.
- The old Node CSV tool (`src/`, `helpers.js`, `env.js`) stays until ticket 07 retires it. Use its CSVs in `tests/outputs/` only as a rough cross-check; they contain the bugs listed in the plan.

## Data rules

- Demos live in `demos/` and output in `data/`; both are gitignored and overridable with `CS2_DEMO_DIR` and `CS2_DATA_DIR`. Never commit demos, data, radar images or anything derived from them.
- A match's ID is the SHA-256 of its demo file. Ingest is idempotent: an already-ingested hash with the same parser and schema version is skipped.
- Every Steam ID is stored as text.
- Chat, crosshair codes and skins are not captured unless a flag asks for them.
- Each match folder records the parser version, schema version and ingest time.

## Ground truth

The game's own scoreboard fields (`kills_total`, `deaths_total`, `assists_total`, `headshot_kills_total`, `damage_total`, `utility_damage_total`) at the last live `round_end` tick are the check for every stat built from events. A stat change is done when the scoreboard check is green on the fixture demo and the mismatch report across the demo sample (`ingest/tests/sample_demos.txt`) is no worse than before.

## Working here

- The fixture demo is `demos/g011-ANC.dem`. Integration tests skip with a clear message when it is absent.
- The user develops on Windows. Use `pathlib`, and keep commands runnable from PowerShell.
- Parse a demo once per ingest: one `parse_events` call for all events, one `parse_grenades` call, and tick data in chunks of at most 50,000 ticks plus one small `inventory` call (decision 12). Each parser call passes over the whole file, so don't add calls lightly.
- Ingest peaks at about 1 GB for a 15-round demo and up to about 2 GB for a long overtime match. Run at most two demos in parallel on a typical machine.
