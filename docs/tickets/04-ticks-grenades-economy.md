# 04 Ticks, grenade paths and economy

Blocked by: 02

## Do

- `ticks.parquet`: every tick in the live window, alive players only, the fields listed in `docs/data-capture.md`, from one `parse_ticks` call. Round X/Y/Z to 0.1 and angles to 0.01 as float32; zstd compression.
- `grenades.parquet`: rows with a position only, plus a per-grenade summary (throw tick and point, landing tick and point, linked detonation).
- `economy.parquet`: freeze-end and round-end snapshots per player, with `buy_type` from the constants module.
- Record input-field coverage in `meta.json`.
- Add the shooter's `yaw`, `pitch` and speed to `shots` (left from ticket 03: speed needs consecutive ticks). Fold the sampled-ticks request in `parse.py` into the one full `parse_ticks` call.

## Done when

- On `g011-ANC`: 622,396 tick rows (within a few rows if the window rule changes), about 17 MB; 145,956 grenade path rows; 300 economy rows (10 players x 15 rounds x 2).
- Peak memory for one demo stays under 2 GB and the whole ingest of one demo under 20 s on the user's machine; log both per demo.
- Max derived speed per tick is at most about 260 units/s outside jumps and falls (sanity check, logged not enforced).
