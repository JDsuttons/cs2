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
A1, A2, A3 = TEAM_A[:3]  # CT for rounds 1-12
B1, B2, B3 = TEAM_B[:3]


def tables_of(parsed):
    window = live_window(parsed.events)
    rounds = build_rounds(parsed.events, parsed.key_ticks, window)
    index = RoundIndex(rounds, window)
    return build_event_tables(parsed.events, parsed.key_ticks, rounds, index, "m1")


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
        df = pd.DataFrame(rows).astype({"user_steamid": "string"})
        return df.assign(round=1)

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

    def test_killing_hit_with_no_health_known_is_capped_at_100(self) -> None:
        damage = self.frame([hurt(10, B1, A1, 80, 0), hurt(20, B1, A2, 137, 0)])
        assert capped_damage(damage, self.health([])).tolist() == [80, 100]

    def test_a_hit_that_leaves_the_victim_alive_counts_in_full(self) -> None:
        # The victim's own tick row is dead (they are controlling a bot): still counted.
        damage = self.frame([hurt(10, B1, A1, 34, 66)])
        assert capped_damage(damage, self.health([(9, A1, 0)])).tolist() == [34]

    def test_killing_hit_without_a_living_tick_row_uses_the_previous_hit(self) -> None:
        damage = self.frame(
            [hurt(10, B1, A1, 34, 66), hurt(20, B1, A1, 34, 32), hurt(30, B1, A1, 88, 0)]
        )
        health = self.health([(9, A1, 0), (19, A1, 0), (29, A1, 0)])
        assert capped_damage(damage, health).tolist() == [34, 34, 32]

    def test_previous_hits_are_per_round(self) -> None:
        damage = self.frame([hurt(10, B1, A1, 40, 60), hurt(2000, B1, A1, 120, 0)])
        damage["round"] = [1, 2]
        assert capped_damage(damage, self.health([])).tolist() == [40, 100]

    def test_unnamed_victims_in_a_round_are_one_bot(self) -> None:
        damage = self.frame([hurt(10, B1, None, 96, 4), hurt(20, B2, None, 137, 0)])
        damage["user_name"] = pd.array([None, None], dtype="string")
        assert capped_damage(damage, self.health([])).tolist() == [96, 4]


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
    add_event(
        parsed, "hegrenade_detonate", [{"tick": freeze + 10, "user_steamid": A1, "entityid": 7}]
    )
    damage = tables_of(parsed)["damage"]
    assert damage["dmg_health_capped"].tolist() == [30, 10, 10]
    assert damage["is_utility"].tolist() == [True, True, False]
    assert damage["is_grenade_impact"].tolist() == [False, False, False]
    assert damage["team_damage"].tolist() == [False, True, False]


def test_grenade_impacts_are_not_utility_damage(parsed) -> None:
    _, freeze, _ = round_ticks(parsed, 1)
    add_event(
        parsed,
        "player_hurt",
        [
            hurt(freeze + 5, A1, B1, 1, 99, weapon="hegrenade"),  # in flight, before it goes off
            hurt(freeze + 40, A1, B1, 20, 79, weapon="hegrenade"),  # the explosion
            hurt(freeze + 50, A2, B2, 1, 99, weapon="molotov"),  # a molotov hitting a player
            hurt(freeze + 60, A2, B2, 8, 91, weapon="inferno"),  # its fire
            hurt(freeze + 70, A1, B2, 1, 90, weapon="flashbang"),
        ],
    )
    add_event(
        parsed, "hegrenade_detonate", [{"tick": freeze + 40, "user_steamid": A1, "entityid": 7}]
    )
    damage = tables_of(parsed)["damage"]
    assert damage["is_grenade_impact"].tolist() == [True, False, True, False, True]
    assert damage["is_utility"].tolist() == [False, True, False, True, False]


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
                kill(freeze + 30, A1, A2),  # team kill: neither adds nor takes away a kill
                kill(freeze + 40, B3, B3),  # suicide: a death, no kill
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
        add_event(
            parsed, "hegrenade_detonate", [{"tick": freeze + 5, "user_steamid": A1, "entityid": 7}]
        )
        tables = tables_of(parsed)
        stats = stats_from_events(tables["kills"], tables["damage"])

        assert stats.loc[A1].to_dict() == {
            "kills": 2,
            "deaths": 0,
            "assists": 0,
            "headshot_kills": 1,
            "damage": 40,
            "utility_damage": 40,
        }
        assert stats.loc[A2, "assists"] == 1
        assert stats.loc[A2, "deaths"] == 1
        assert stats.loc[B1, "deaths"] == 1
        assert stats.loc[B3, "deaths"] == 1
        assert stats.loc[B3, "kills"] == 0

    def test_bomb_deaths_and_teammate_assists_are_not_counted(self, parsed) -> None:
        _, freeze, _ = round_ticks(parsed, 1)
        add_event(
            parsed,
            "player_death",
            [
                kill(freeze + 10, None, A1, weapon="planted_c4"),
                # B2 is on the victim's team: the game gives no assist.
                kill(freeze + 20, A2, B1, assister=B2),
            ],
        )
        tables = tables_of(parsed)
        stats = stats_from_events(tables["kills"], tables["damage"])
        assert A1 not in stats.index or stats.loc[A1, "deaths"] == 0
        assert B2 not in stats.index or stats.loc[B2, "assists"] == 0
        assert stats.loc[B1, "deaths"] == 1

    def test_bot_takeover_is_not_credited(self, parsed) -> None:
        _, freeze, _ = round_ticks(parsed, 2)
        add_event(
            parsed,
            "player_death",
            [
                kill(freeze + 10, A1, B1),  # B1 dies, then takes over a bot
                kill(freeze + 20, B1, A2),  # the bot's kill
                kill(freeze + 30, A1, B1),  # the bot's death
            ],
        )
        add_event(
            parsed,
            "player_hurt",
            [
                hurt(freeze + 15, B1, A2, 30, 70),  # the bot's damage
                hurt(freeze + 25, A1, B1, 34, 66),  # damage to the bot counts for A1
            ],
        )
        tables = tables_of(parsed)
        kills = tables["kills"]
        assert kills["user_controls_bot"].tolist() == [False, False, True]
        assert kills["attacker_controls_bot"].tolist() == [False, True, False]
        assert tables["damage"]["attacker_controls_bot"].tolist() == [True, False]
        stats = stats_from_events(kills, tables["damage"])
        assert stats.loc[B1, ["kills", "deaths", "damage"]].tolist() == [0, 1, 0]
        assert stats.loc[A1, ["kills", "damage"]].tolist() == [2, 34]

    def test_grenades_and_freeze_time_deaths_do_not_start_bot_control(self, parsed) -> None:
        _, freeze, _ = round_ticks(parsed, 2)
        add_event(
            parsed,
            "player_death",
            [
                kill(freeze - 50, B1, B1, weapon="world"),  # in freeze time: respawns
                kill(freeze + 10, B1, A1),
                kill(freeze + 20, A2, B2),
                kill(freeze + 30, B2, A3, weapon="hegrenade"),  # B2's grenade, after death
            ],
        )
        kills = tables_of(parsed)["kills"]
        assert not kills["attacker_controls_bot"].any()
        assert not kills["user_controls_bot"].any()

    def test_events_after_the_scoreboard_tick_are_left_out(self, parsed) -> None:
        _, _, end = round_ticks(parsed, 15)
        add_event(parsed, "player_death", [kill(end + 30, A1, A1, weapon="world")])
        tables = tables_of(parsed)
        assert stats_from_events(tables["kills"], tables["damage"], until_tick=end).empty

    def test_compare_against_game_scoreboard(self, parsed) -> None:
        window = live_window(parsed.events)
        rounds = build_rounds(parsed.events, parsed.key_ticks, window)
        last_end = int(rounds["end_tick"].iloc[-1])
        st = parsed.key_ticks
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
