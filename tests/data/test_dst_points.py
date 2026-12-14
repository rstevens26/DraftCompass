"""Hand-scored fictional NFL game and data-pack integration for B.1a."""

import csv
import gzip
import io

import pytest

from draftcompass.data.dst_points import (
    DEFENSIVE_TRY, OPA, OTHER_OFFENSE, OTHER_RETURN, PBP_COLUMNS, SAFETY, STPA,
    game_facts, play_ledger, schedule_games,
)
from draftcompass.data.inputs import DataError


def source_rows(headers, rows):
    handle = io.StringIO(newline='')
    writer = csv.DictWriter(handle, fieldnames=headers, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return handle.getvalue().encode()


def scoreboard_schedule(home=31, away=24):
    headers = ('season', 'game_type', 'week', 'game_id', 'home_team', 'away_team', 'home_score', 'away_score')
    row = dict(zip(headers, (2025, 'REG', 1, 'synthetic-1', 'IND', 'JAX', home, away)))
    return source_rows(headers, [row])


def play(play_id, home, away, team, **flags):
    return {'season': 2025, 'season_type': 'REG', 'week': 1, 'game_id': 'synthetic-1', 'play_id': play_id,
            'home_team': 'IND', 'away_team': 'JAX', 'total_home_score': home, 'total_away_score': away,
            'posteam': team, **flags}


def fictional_plays():
    pass_td = play(17, 6, 0, 'IND', touchdown=1, td_team='IND', pass_touchdown=1)
    return [
        pass_td, pass_td.copy(),
        play(19, 7, 0, 'IND', extra_point_attempt=1, extra_point_result='good'),
        play(20, 10, 0, 'IND', field_goal_result='made'),
        play(22, 10, 6, 'IND', touchdown=1, td_team='JAX', return_touchdown=1, punt_attempt=1, punt_returner_player_id='fake'),
        play(23, 10, 8, 'JAX', two_point_attempt=1, two_point_conv_result='success'),
        play(24, 16, 8, 'JAX', touchdown=1, td_team='IND'),
        play(25, 16, 8, 'IND', extra_point_attempt=1, extra_point_result='failed'),
        play(26, 16, 8, 'IND', touchdown=1, td_team='IND', play_type='no_play'),
        play(27, 22, 8, 'IND', touchdown=1, td_team='IND', fumble=1),
        play(28, 23, 8, 'IND', extra_point_attempt=1, extra_point_result='good'),
        play(29, 23, 14, 'IND', touchdown=1, td_team='JAX', play_type='field_goal', field_goal_result='blocked'),
        play(30, 23, 15, 'JAX', extra_point_attempt=1, extra_point_result='good'),
        play(31, 25, 15, 'JAX', safety=1, play_type='no_play'),
        play(32, 31, 15, 'IND', touchdown=1, td_team='IND', rush_touchdown=1),
        play(33, 31, 17, 'IND', two_point_attempt=1, two_point_conv_result='failure', defensive_two_point_conv=1),
        play(34, 31, 23, 'JAX', touchdown=1, td_team='JAX', return_touchdown=1, kickoff_attempt=1, kickoff_returner_player_id='fake'),
        play(35, 31, 24, 'JAX', extra_point_attempt=1, extra_point_result='good'),
    ]


def score_rows(rows, home=31, away=24):
    games = schedule_games(scoreboard_schedule(home, away), 2025)
    report = {}
    ledger, scores = play_ledger(gzip.compress(source_rows(PBP_COLUMNS, rows)), games, 2025, report)
    return ledger, game_facts(games, ledger, scores, report), report


def test_draft_scoring_ledger_categories_and_tries():
    ledger, facts, report = score_rows(fictional_plays())
    assert report['category_points'] == {
        OPA: 16, STPA: 15, OTHER_OFFENSE: 7, OTHER_RETURN: 13, SAFETY: 2, DEFENSIVE_TRY: 2,
    }
    assert report['duplicate_plays'] == 1
    assert report['nullified_plays'] == 1
    assert report['reconciliation_mismatches'] == report['unclassified'] == []
    assert [(team, opa, stpa) for _, team, _, opa, stpa in facts] == [('IND', 0, 15), ('JAX', 16, 0)]
    assert ledger['synthetic-1', 23, 'JAX'].touchdown_play == 22
    assert ledger['synthetic-1', 25, 'IND'].points == 0
    assert ledger['synthetic-1', 25, 'IND'].touchdown_play == 24
    assert ('synthetic-1', 26, 'IND') not in ledger
    assert ledger['synthetic-1', 33, 'JAX'].category == DEFENSIVE_TRY


def test_scoreboard_disagreement_and_unknown_are_not_zero():
    _, _, report = score_rows(fictional_plays(), home=32)
    assert len(report['reconciliation_mismatches']) == 1
    bad = fictional_plays()
    bad[0] = {**bad[0], 'touchdown': 0}
    bad[1] = bad[0].copy()
    _, _, report = score_rows(bad)
    assert report['unclassified'] and report['reconciliation_mismatches']
    bad[1] = {**bad[1], 'defensive_two_point_conv': 1}
    with pytest.raises(DataError, match='Conflicting duplicate play'):
        score_rows(bad)


@pytest.mark.parametrize('flags', [
    {'play_type': 'punt', 'punt_attempt': 1, 'punt_blocked': 1, 'return_touchdown': 1, 'punt_returner_player_id': 'fake'},
    {'play_type': 'kickoff', 'kickoff_attempt': 1, 'own_kickoff_recovery_td': 1, 'return_touchdown': 1, 'kickoff_returner_player_id': 'fake'},
    {'play_type': 'field_goal', 'field_goal_result': 'missed', 'return_touchdown': 1},
])
def test_other_kicking_returns_do_not_count_as_special_teams_points_allowed(flags):
    row = play(1, 0, 6, 'IND', touchdown=1, td_team='JAX', **flags)
    ledger, _, report = score_rows([row], home=0, away=6)
    assert ledger['synthetic-1', 1, 'JAX'].category == OTHER_RETURN
    assert report['category_points'][STPA] == 0 and not report['unclassified']


def test_scoring_rejects_duplicate_canonical_facts(league_config, phase_c_pack):
    from contextlib import closing
    import sqlite3

    from draftcompass.league.config import normalize_config, score_config_pack

    with closing(sqlite3.connect(phase_c_pack)) as conn:
        conn.executemany("INSERT INTO stat_dataset VALUES (?, 'fictional', 2025, ?)", [('raw-a', 'a' * 64), ('raw-b', 'a' * 64)])
        conn.executemany("INSERT INTO player_game_stat VALUES (?, 'dc-000001', 'game', 2025, 'REG', 1, 'JAX', 'JAX', 'rush_att', '3')",
                         [('raw-a',), ('raw-b',)])
        with pytest.raises(DataError, match='Duplicate canonical stat'):
            score_config_pack(normalize_config(league_config), conn, 2025, 'REG')
