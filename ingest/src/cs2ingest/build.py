"""Turn a parsed demo into the tables and meta fields of one match folder."""

from dataclasses import dataclass, field

import pandas as pd

from cs2ingest.parse import ParsedDemo
from cs2ingest.rounds import build_rounds, live_window, parser_final_score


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
    rounds = build_rounds(parsed.events, parsed.team_ticks, window)
    last = rounds.iloc[-1]
    parser_score = parser_final_score(parsed.team_ticks, rounds)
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
    return MatchOutput(
        tables={"header": header, "rounds": _with_match_id(rounds, match_id)},
        meta={
            "live_window": window.to_meta(),
            "round_count": len(rounds),
            # Sides as they stood in the last round.
            "final_score": final_score,
        },
    )
