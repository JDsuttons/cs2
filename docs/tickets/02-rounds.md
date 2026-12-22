# 02 Live match window and rounds

Blocked by: 01

## Do

Implement the live window, round numbering, boundaries and sides exactly as `docs/data-capture.md` describes. Write `rounds.parquet` and add the window and round count to `meta.json`. Expose a helper that maps any tick to its live round and `round_seconds`, used by every later table.

## Done when

- `g011-ANC` gives 15 rounds, window 2786 to 85544, winning sides CT for rounds 1 to 6 and 8 to 11 and T for rounds 7 and 12 to 15, sides swapping after round 12, and a final score of 13 to 2 (`team_nikiminajh` over `team_Swinny1`).
- Every demo in the sample (`ingest/tests/sample_demos.txt`, decision 9) produces a rounds table whose round count equals the two teams' `team_rounds_total` from the parser at the last `round_end`. `g048-INF` and `g056-NUKE` (blank `team_rounds_total` in the old CSVs) get their score from the rounds table; note in the test what the parser returned for them.
- Overtime matches (the longest has 36 rounds) number and side-swap correctly.
- Unit tests cover: knife round present, no knife round, missing `cs_win_panel_match`.
