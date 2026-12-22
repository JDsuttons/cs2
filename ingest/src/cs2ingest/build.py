"""Turn a parsed demo into the tables and meta fields of one match folder."""

from dataclasses import dataclass, field

import pandas as pd

from cs2ingest.economy import build_economy
from cs2ingest.events import build_event_tables, raw_event_counts
from cs2ingest.grenades import build_grenade_tables
from cs2ingest.parse import ParsedDemo
from cs2ingest.rounds import RoundIndex, build_rounds, live_window, parser_final_score
from cs2ingest.scoreboard import game_scoreboard
from cs2ingest.ticks import add_shooter_state, build_ticks_table, input_coverage


@dataclass
class MatchOutput:
    # Table name to rows; each becomes <name>.parquet.
    tables: dict[str, pd.DataFrame]
    # Extra meta.json fields.
    meta: dict = field(default_factory=dict)


def _with_match_id(df: pd.DataFrame, match_id: str) -> pd.DataFrame:
    return pd.concat(
        [pd.Series([match_id] * len(df), name="match_id", dtype="string", index=df.index), df],
        axis=1,
    )


def build_match(parsed: ParsedDemo, match_id: str) -> MatchOutput:
    header = pd.DataFrame([{"match_id": match_id, **parsed.header}])
    window = live_window(parsed.events)
    rounds = build_rounds(parsed.events, parsed.key_ticks, window)
    last = rounds.iloc[-1]
    parser_score = parser_final_score(parsed.key_ticks, rounds)
    final_score = {
        side: {
            "team_clan_name": last[f"{side.lower()}_team_clan_name"]
            if pd.notna(last[f"{side.lower()}_team_clan_name"])
            else None,
            "rounds_won": int(last[f"{side.lower()}_score"]),
            "parser_team_rounds_total": parser_score[side],
        }
        for side in ("T", "CT")
    }
    index = RoundIndex(rounds, window)
    events = build_event_tables(parsed.events, parsed.key_ticks, rounds, index, match_id)
    scoreboard = _with_match_id(game_scoreboard(parsed.key_ticks, rounds), match_id)
    economy = build_economy(parsed.key_ticks, parsed.snapshots, rounds, match_id)
    ticks, speed_check = build_ticks_table(parsed.ticks, index, match_id)
    events["shots"] = add_shooter_state(events["shots"], ticks)
    grenades = build_grenade_tables(parsed.grenades, parsed.events, index, match_id)
    return MatchOutput(
        tables={
            "header": header,
            "rounds": _with_match_id(rounds, match_id),
            **events,
            "scoreboard": scoreboard,
            "ticks": ticks,
            **grenades,
            "economy": economy,
        },
        meta={
            "live_window": window.to_meta(),
            "round_count": len(rounds),
            # Sides as they stood in the last round.
            "final_score": final_score,
            # Rows per event table before the live-window filter.
            "event_counts_raw": raw_event_counts(parsed.events),
            "input_coverage": input_coverage(ticks),
            # Sanity checks: logged, never enforced.
            "checks": {"ground_speed": speed_check},
        },
    )
