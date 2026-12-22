"""Named constants: our choices, not the game's (docs/stats.md).

Change them here, never inline, and record the change in docs/decisions.md.
"""

# A kill trades a teammate's death when it comes within this many seconds of it.
TRADE_WINDOW_SECONDS = 5
# A blind shorter than this does not count as flashing someone.
FLASH_MIN_SECONDS = 1.0

# Buy type from the team's total `current_equip_value` at freeze end (all five players).
# Below ECO_MAX: eco. From FULL_BUY_MIN: full. In between: force.
ECO_MAX_TEAM_EQUIP_VALUE = 5_000
FULL_BUY_MIN_TEAM_EQUIP_VALUE = 20_000

# Sanity check only (logged, not enforced): fastest plausible horizontal speed on the
# ground, in units per second. Knife running speed is 250.
GROUND_SPEED_SANITY_MAX = 260.0
