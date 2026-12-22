import pandas as pd
import pytest

from cs2ingest.events import COMMON_COLUMNS, build_event_tables, capped_damage
from cs2ingest.rounds import RoundIndex, build_rounds, live_window
from cs2ingest.scoreboard import STATS, compare, game_scoreboard, stats_from_events
from synthetic import (
    TEAM_A,
    TEAM_B,
    add_event,
    regulation_winners,
    round_ticks,
    set_health,
    synthetic_match,
)

WINNERS = regulation_winners(set(range(1, 7)) | set(range(8, 12)), 15)
A1, A2, B1, B2 = TEAM_A[0], TEAM_A[1], TEAM_B[0], TEAM_B[1]  # A is CT for rounds 1-12


def tables_of(parsed):
    window = live_window(parsed.events)
    rounds = build_rounds(parsed.events, parsed.sampled_ticks, window)
    index = RoundIndex(rounds, window)
    return build_event_tables(parsed.events, parsed.sampled_ticks, rounds, index, "m1")


def kill(tick, attacker, victim, **extra):
    row = {
        "tick": tick,
        "attacker_steamid": attacker,
        "attacker_name": "a",
        "user_steamid": victim,
        "user_name": "u",
        "assister_steamid": extra.pop("assister", None),
        "weapon": extra.pop("weapon", "ak47"),
        "headshot": extra.pop("headshot", False),
        "dmg_health": 100,
        "weapon_itemid": "123",
        "weapon_fauxitemid": "456",
        "weapon_originalowner_xuid": "789",
        "total_rounds_played": 0,
    }
    row.update(extra)
    return row


def hurt(tick, attacker, victim, dmg, health_after, weapon="ak47"):
    return {
        "tick": tick,
        "attacker_steamid": attacker,
        "user_steamid": victim,
        "dmg_health": dmg,
        "health": health_after,
        "weapon": weapon,
    }


@pytest.fixture
def parsed():
    return synthetic_match(WINNERS)


class TestCappedDamage:
    def frame(self, rows):
        return pd.DataFrame(rows).astype({"user_steamid": "string"})

    def health(self, rows):
        return pd.DataFrame(rows, columns=["tick", "steamid", "health"]).astype(
            {"steamid": "string"}
        )

    def test_hit_below_remaining_health_is_unchanged(self) -> None:
        damage = self.frame([hurt(10, B1, A1, 27, 73)])
        assert capped_damage(damage, self.health([(9, A1, 100)])).tolist() == [27]

    def test_overkill_is_capped_at_remaining_health(self) -> None:
        damage = self.frame([hurt(10, B1, A1, 153, 0)])
        assert capped_damage(damage, self.health([(9, A1, 40)])).tolist() == [40]

    def test_hits_in_the_same_tick_share_remaining_health_in_event_order(self) -> None:
        damage = self.frame(
            [hurt(10, B1, A1, 30, 20), hurt(10, B2, A1, 30, 0), hurt(10, B1, A1, 30, 0)]
        )
        assert capped_damage(damage, self.health([(9, A1, 50)])).tolist() == [30, 20, 0]

    def test_same_tick_on_different_victims_is_independent(self) -> None:
        damage = self.frame([hurt(10, B1, A1, 60, 0), hurt(10, B1, A2, 60, 0)])
        health = self.health([(9, A1, 50), (9, A2, 100)])
        assert capped_damage(damage, health).tolist() == [50, 60]

    def test_missing_health_falls_back_to_raw_damage(self) -> None:
        damage = self.frame([hurt(10, B1, A1, 80, 0)])
        assert capped_damage(damage, self.health([])).tolist() == [80]


def test_tables_keep_live_window_rows_with_common_columns_first(parsed) -> None:
    start, freeze, end = round_ticks(parsed, 2)
    add_event(parsed, "player_death", [kill(50, B1, A1), kill(freeze + 640, B1, A1)])
    tables = tables_of(parsed)

    kills = tables["kills"]
    assert list(kills.columns[:4]) == COMMON_COLUMNS
    assert len(kills) == 1  # the warmup kill at tick 50 is dropped
    row = kills.iloc[0]
    assert (row["match_id"], row["round"], row["round_seconds"]) == ("m1", 2, 10.0)
    assert set(tables) == {"kills", "damage", "shots", "blinds", "utility", "bomb", "items"}


def test_exit_kill_belongs_to_the_round_that_ended(parsed) -> None:
    _, _, end = round_ticks(parsed, 3)
    add_event(parsed, "player_death", [kill(end + 50, A1, B1)])
    assert tables_of(parsed)["kills"]["round"].tolist() == [3]


def test_skin_and_item_ids_are_dropped_and_steamids_are_text(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 1)
    add_event(parsed, "player_death", [kill(freeze + 10, A1, B1)])
    add_event(parsed, "item_equip", [{"tick": freeze + 5, "user_steamid": A1, "ispainted": True}])
    tables = tables_of(parsed)
    kills = tables["kills"]
    for col in ("weapon_itemid", "weapon_fauxitemid", "weapon_originalowner_xuid"):
        assert col not in kills
    assert "total_rounds_played" not in kills
    assert "ispainted" not in tables["items"]
    assert kills["attacker_steamid"].dtype == "string"
    assert pd.isna(kills.loc[0, "assister_steamid"])


def test_kill_flags(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 1)
    add_event(
        parsed,
        "player_death",
        [
            kill(freeze + 10, A1, B1),  # enemy kill
            kill(freeze + 20, A1, A2),  # team kill
            kill(freeze + 30, B2, B2, weapon="hegrenade"),  # suicide
            kill(freeze + 40, None, A1, weapon="world", attacker_team_num=None),  # world death
        ],
    )
    kills = tables_of(parsed)["kills"]
    assert kills["team_kill"].tolist() == [False, True, False, False]
    assert kills["suicide"].tolist() == [False, False, True, False]


def test_blind_flags(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 1)
    blind = {"blind_duration": 2.0, "entityid": 1}
    add_event(
        parsed,
        "player_blind",
        [
            {"tick": freeze + 10, "attacker_steamid": A1, "user_steamid": B1, **blind},
            {"tick": freeze + 10, "attacker_steamid": A1, "user_steamid": A2, **blind},
            {"tick": freeze + 10, "attacker_steamid": A1, "user_steamid": A1, **blind},
        ],
    )
    blinds = tables_of(parsed)["blinds"]
    assert blinds["team_flash"].tolist() == [False, True, False]
    assert blinds["self_flash"].tolist() == [False, False, True]


def test_damage_columns(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 1)
    set_health(parsed, B1, freeze + 9, 30)
    add_event(
        parsed,
        "player_hurt",
        [
            hurt(freeze + 10, A1, B1, 50, 0, weapon="hegrenade"),
            hurt(freeze + 20, A1, A2, 10, 90, weapon="inferno"),
            hurt(freeze + 30, A1, B2, 10, 90, weapon="ak47"),
        ],
    )
    damage = tables_of(parsed)["damage"]
    assert damage["dmg_health_capped"].tolist() == [30, 10, 10]
    assert damage["is_utility"].tolist() == [True, True, False]
    assert damage["team_damage"].tolist() == [False, True, False]


def test_bomb_site_letters(parsed) -> None:
    start, freeze, end = round_ticks(parsed, 4)
    add_event(
        parsed,
        "bomb_planted",
        [
            {
                "tick": freeze + 300,
                "user_steamid": B1,
                "site": 302,
                "user_last_place_name": "BombsiteB",
            }
        ],
    )
    add_event(parsed, "bomb_defused", [{"tick": freeze + 600, "user_steamid": A1, "site": 302}])
    add_event(parsed, "bomb_dropped", [{"tick": freeze + 100, "user_steamid": B1}])
    bomb = tables_of(parsed)["bomb"].set_index("kind")
    assert bomb.loc["bomb_planted", "site"] == "B"
    assert bomb.loc["bomb_defused", "site"] == "B"
    assert pd.isna(bomb.loc["bomb_dropped", "site"])
    assert bomb.loc["bomb_planted", "site_entity"] == 302


def test_multi_source_tables_have_kind_and_are_in_tick_order(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 1)
    add_event(parsed, "hegrenade_detonate", [{"tick": freeze + 50, "entityid": 7}])
    add_event(parsed, "smokegrenade_detonate", [{"tick": freeze + 20, "entityid": 8}])
    utility = tables_of(parsed)["utility"]
    assert utility["kind"].tolist() == ["smokegrenade_detonate", "hegrenade_detonate"]
    assert utility["tick"].is_monotonic_increasing


class TestScoreboardStats:
    def test_stats_follow_docs_stats_md(self, parsed) -> None:
        _, freeze, _ = round_ticks(parsed, 1)
        add_event(
            parsed,
            "player_death",
            [
                kill(freeze + 10, A1, B1, headshot=True, assister=A2),
                kill(freeze + 20, A1, B2),
                kill(freeze + 30, A1, A2),  # team kill: costs A1 a kill
                kill(freeze + 40, B1, B1),  # suicide: a death, no kill
            ],
        )
        add_event(
            parsed,
            "player_hurt",
            [
                hurt(freeze + 5, A1, B1, 40, 60, weapon="hegrenade"),
                hurt(freeze + 6, A1, A2, 40, 60),  # team damage: not counted
                hurt(freeze + 7, B1, B1, 5, 55),  # self damage: not counted
            ],
        )
        tables = tables_of(parsed)
        stats = stats_from_events(tables["kills"], tables["damage"])

        assert stats.loc[A1].to_dict() == {
            "kills": 1,
            "deaths": 0,
            "assists": 0,
            "headshot_kills": 1,
            "damage": 40,
            "utility_damage": 40,
        }
        assert stats.loc[A2, "assists"] == 1
        assert stats.loc[A2, "deaths"] == 1
        assert stats.loc[B1, "deaths"] == 2
        assert stats.loc[B1, "kills"] == 0

    def test_compare_against_game_scoreboard(self, parsed) -> None:
        window = live_window(parsed.events)
        rounds = build_rounds(parsed.events, parsed.sampled_ticks, window)
        last_end = int(rounds["end_tick"].iloc[-1])
        st = parsed.sampled_ticks
        st.loc[(st["tick"] == last_end) & (st["steamid"] == A1), "kills_total"] = 2
        game = game_scoreboard(st, rounds)
        assert len(game) == 10
        assert (game["tick"] == last_end).all()

        ours = pd.DataFrame({stat: [1] for stat in STATS}, index=pd.Index([A1], name="steamid"))
        report = compare(game, ours)
        assert len(report) == 10 * len(STATS)
        a1_kills = report[(report["steamid"] == A1) & (report["stat"] == "kills")].iloc[0]
        assert (a1_kills["ours"], a1_kills["game"], a1_kills["difference"]) == (1, 2, -1)
        others = report[report["steamid"] != A1]
        assert (others["ours"] == 0).all() and (others["difference"] == 0).all()
