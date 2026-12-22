# cs2 demo-parser

## Python ingest (new)

Needs [uv](https://docs.astral.sh/uv/). From the repo root, in PowerShell:

```
uv sync
uv run cs2 ingest                 # every demo in CS2_DEMO_DIR, else demos/
uv run cs2 ingest demos\g011-ANC.dem other\folder
uv run cs2 check                  # event stats against the game's scoreboard -> data/check-report.csv
uv run pytest
uv run pytest -m sample           # checks across the 15 demos in ingest/tests/sample_demos.txt (about 7 min)
uv run ruff check
```

Each demo becomes `data/matches/<sha256>/` (`meta.json` and one Parquet file per table: `header`, `rounds`, `kills`, `damage`, `shots`, `blinds`, `utility`, `bomb`, `items`, `scoreboard`, `ticks`, `grenades`, `grenade_throws`, `economy`); set `CS2_DATA_DIR` to write elsewhere. Demos already ingested with the same parser and schema version are skipped, byte-identical copies are reported as duplicates, and failures go to `data/ingest-errors.jsonl`. See `docs/plan.md` for where this is going.

The Node tool below stays until ticket 07 retires it.

Parses CS2 `.dem` demo files into CSV datasets using [`@laihoe/demoparser2`](https://github.com/LaihoE/demoparser) — either for a single match, or batched across an entire library of demos.

## Requirements

- Node.js 18+
- Demo files placed in `demos/` (this directory is gitignored — bring your own `.dem` files)

## Setup

```
npm install
```

## Usage

### Single demo

```
npm run parse                      # parses the default demo (g080-anc)
npm run parse -- g001-DD2          # parses demos/g001-DD2.dem
npm run parse -- g001-DD2 player_death   # only run one event
```

Writes three files per demo into `tests/outputs/`:

| File | Contents |
|---|---|
| `<demo>-ph.csv` | game header |
| `<demo>-pd.csv` | player deaths |
| `<demo>-pt.csv` | end-of-game scoreboard |

### Batch — every demo in `demos/`

```
npm run parse:all
```

Processes every `.dem` file in `demos/`, printing `ok`/`FAIL` per file and a summary at the end. A malformed or partial demo is logged and skipped rather than aborting the run. Writes three season-wide files into `tests/outputs/`, each row tagged with a `demo_id` column (the source filename, minus `.dem`) so it's traceable back to its match:

- `game_headers.csv`
- `player_deaths.csv`
- `scoreboards.csv`

## Adding a new event

Events are declared in [`src/events.js`](src/events.js) as `{ outputSuffix, seasonFile, columns, extract(demo) }`. `extract` receives the result of [`loadDemo()`](src/loadDemo.js) — `{ data, header, mapName }` — and returns an array of row objects keyed by `columns`. Add an entry there; both `src/run.js` (single demo) and `src/batch.js` (all demos) pick it up automatically.

## Tests

```
npm test
```

Runs `node`'s built-in test runner over `tests/unit/`. Most tests are pure logic and need no fixtures. A few (`parse-integration.test.js`) run the real parser against `demos/g080-anc.dem` and are skipped automatically if that file isn't present locally.
