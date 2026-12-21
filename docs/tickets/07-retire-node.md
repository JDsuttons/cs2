# 07 Retire the Node CSV tool

Blocked by: 06

## Do

Delete `src/`, `helpers.js`, `env.js`, `funcs.txt`, `tests/allevents.js`, `tests/unit/`, `package.json`, `package-lock.json` and `node_modules/` (`package.json` also lists `npm` itself as a dependency). Remove the old CSVs from `tests/outputs/`. Rewrite `README.md` for the new commands. Git history keeps the old code.

## Done when

- The repo matches the layout in `docs/plan.md` (minus `web/`, which comes later).
- `uv run cs2 ingest`, `check`, `catalogue` and `export-csv` work from a fresh clone with only `demos/` added, following the README.
