# 05 Scoreboard check across every demo

Blocked by: 03

## Do

- A command, `uv run cs2 check`, that compares kills, deaths, assists, headshot kills, damage and utility damage computed from the event tables against the parser's `*_total` fields at the last live `round_end`, for every ingested match.
- Write a report (`data/check-report.csv`): match, player, stat, ours, game's, difference.
- An integration test that runs the check on `g011-ANC` and requires zero differences.
- Investigate every mismatch pattern the report shows, fix the recipe or document the exception in `docs/data-capture.md`. The utility damage 1-point gap on `g011-ANC` is the first.

## Done when

- `g011-ANC` is exact on all six stats.
- The report over all 79 matches is either all zero or every remaining difference has a written cause.
