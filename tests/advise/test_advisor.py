from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
import json
import sqlite3
import subprocess
import sys
from threading import Event

import pytest

from draftcompass.advise import advise, canonical_json, record_display
from draftcompass.advise import board as advisor
from draftcompass.advise.record import RejectedDisplay
from draftcompass.data.pack import canonical_digest
from draftcompass.draft.replay import new_draft, show_draft, submit
from draftcompass.league.config import import_config, normalize_config


def uid(number):
    return f'dc-{number:06}'


@pytest.fixture
def advisor_pack(phase_c_pack):
    with closing(sqlite3.connect(phase_c_pack)) as conn:
        conn.execute("INSERT INTO nfl_team VALUES ('DET', 'Fictional DET')")
        conn.execute("INSERT INTO player_team VALUES (?, 'DET', '2026-08-22', NULL, 'fixture')", (uid(10),))
        sample = [
            (1, 'QB', 'DET', '2'), (2, 'RB', 'DET', '3.4'), (3, 'WR', 'JAX', '4.1'),
            (4, 'RB', 'DET', '4.1'), (5, 'TE', 'JAX', '6.4'), (6, 'DST', 'JAX', '7.1'),
            (7, 'RB', 'JAX', '9.0'), (8, 'QB', 'DET', '10.8'), (9, 'QB', 'DET', '11.5'),
        ]
        for rank, position, team, adp in sample:
            player = 'dst-JAX' if position == 'DST' else uid(rank)
            if position != 'DST':
                conn.execute('UPDATE player SET position = ? WHERE player_uid = ?', (position, player))
            conn.execute("INSERT INTO adp_entry VALUES ('fictional', ?, ?, ?, NULL, NULL, NULL, NULL, NULL, ?, ?, ?)",
                         (player, rank, adp, f'Sample {position} {rank}', team, position))
        conn.execute("INSERT INTO stat_dataset VALUES ('fictional-stats', 'fictional', 2025, ?)", ('a' * 64,))
        rb = {'pass_td': 2, 'pass_yd': 250, 'pass_int': 1, 'pass_2pt': 1, 'rush_td': 1, 'rush_yd': -5,
              'rush_att': 8, 'rush_2pt': 1, 'rec_td': 1, 'rec_yd': 30, 'rec': 4, 'targets': 8,
              'rec_2pt': 1, 'fumbles_lost': 1}
        for player, facts in ((uid(2), rb), (uid(4), dict.fromkeys(rb, 0)), ('dst-JAX', {'def_sack': 2})):
            conn.executemany("INSERT INTO player_game_stat VALUES ('fictional-stats', ?, 'fictional-game', 2025, 'REG', 1, 'JAX', 'DET', ?, ?)",
                             ((player, stat, str(value)) for stat, value in facts.items()))
        digest = canonical_digest(conn)
        conn.execute("UPDATE data_pack SET pack_id = ?, digest = ?", (f'dp-{digest[:12]}', digest))
        conn.commit()
    return phase_c_pack


def start(tmp_path, config, pack):
    path = tmp_path / 'workspace.sqlite'
    version = import_config(path, config)['version_id']
    new_draft(path, version, pack, 'practice', 'board')
    return path, 'board', pack


@pytest.fixture
def saved(tmp_path, league_config, advisor_pack):
    return start(tmp_path, league_config, advisor_pack)


def test_rank_filters_comparison_and_read_only(saved):
    path, _, _ = saved
    before = path.read_bytes()
    result = advise(*saved, selected=uid(2))
    assert result['ranking_method'] == 'ADP'
    assert (result['ranked_count'], result['further_ranked_count']) == (5, 4)
    assert [row['adp_rank'] for row in result['ranked']] == [1, 2, 3, 4, 5]
    assert [row['player_uid'] for row in result['ranked']] == [uid(i) for i in range(1, 6)]
    assert result['unranked_count'] == len(result['unranked'])
    assert result['selection']['comparison']['player_uid'] == uid(4)
    assert result['selection']['comparison']['adp_gap'] == '0.7'
    assert result['adp_snapshot']['snapshot_id'] == 'fictional'
    assert result['next_owned_pick'] == 16
    assert result['ranked'][1]['league_points'] == {'season': 2025, 'season_type': 'REG', 'coverage': 'complete', 'points': '41.5'}
    assert result['ranked'][3]['league_points']['points'] == '0'
    assert result['ranked'][4]['league_points']['coverage'] == 'no_games'
    assert result['ranked'][4]['league_points']['points'] is None
    dst = advise(*saved, position='DEF')['ranked'][0]
    assert dst['league_points']['coverage'] == 'partial' and dst['league_points']['points'] == '2'
    assert dst['availability_label'] == 'Likely gone'
    assert dst['availability_evidence'] == {
        'evidence_type': 'likelihood', 'text': 'Based on point ADP and your next pick.',
    }
    assert all(row['availability_label'] in {'Likely gone', 'Toss-up', 'Likely there', None} for row in result['ranked'])
    assert (canonical_json(result) == canonical_json(advise(*saved, selected=uid(2))))
    filtered = advise(*saved, team='det', position='RB', selected=uid(4))
    assert [row['adp_rank'] for row in filtered['ranked']] == [2, 4]
    assert filtered['selection']['comparison']['status'] == 'no_comparison'
    no_adp = advise(*saved, team='DET', selected=uid(10))
    assert [row['player_uid'] for row in no_adp['unranked']] == [uid(10)]
    choice = no_adp['selection']['player']
    assert choice['ranking_reason']['text'] == 'No ADP' and choice['availability_label'] is None
    assert choice['adp_rank'] is None and choice['adp'] is None
    assert no_adp['selection']['comparison']['status'] == 'no_comparison'
    assert advise(*saved, team='KC', position='TE')['status'] == 'empty_filter'
    assert advise(*saved, position='K', selected=uid(81))['selection']['status'] == 'unavailable'
    assert advise(*saved, selected=uid(82))['selection']['status'] == 'unavailable'
    assert path.read_bytes() == before


@pytest.mark.parametrize('point,pick,expected', [
    ('12.99', 16, 'Likely gone'), ('13', 16, 'Toss-up'), ('19', 16, 'Toss-up'), ('19.01', 16, 'Likely there'),
    ('58.64', 69, 'Likely gone'), ('58.65', 69, 'Toss-up'), ('79.35', 69, 'Toss-up'), ('79.36', 69, 'Likely there'),
    ('23.79', 28, 'Likely gone'), ('23.80', 28, 'Toss-up'), ('32.20', 28, 'Toss-up'), ('32.21', 28, 'Likely there'),
    ('28.05', 33, 'Toss-up'), ('37.95', 33, 'Toss-up'), ('38', 33, 'Likely there'),
    (None, 21, None), ('12', None, None),
])
def test_exact_adp_band(point, pick, expected):
    assert advisor.label_for(point, pick) == expected


def test_traded_order_and_consecutive_owner_turns(league_config):
    config = normalize_config(league_config)
    expected = {15: 16, 16: 21, 21: 28, 28: 33, 45: 69, 69: 76}
    for current, later in expected.items():
        assert advisor.next_owned_turn(config, {'overall_pick': current}, '04') == later
    assert advisor.next_owned_turn(config, {'overall_pick': 1}, '12') == 12
    assert advisor.next_owned_turn(config, {'overall_pick': 12}, '12') == 13
    assert advisor.next_owned_turn(config, {'overall_pick': 213}, '04') is None
    assert advisor.next_owned_turn(config, None, '04') is None


def test_starter_max_does_not_exclude_and_owner_capacity_does(tmp_path, league_config, advisor_pack):
    league_config['teams'] = [{'team_id': '04', 'is_me': True, 'name': 'Solo test'}]
    league_config.update(snake_order=['04'], rounds=19, trades=[])
    saved = start(tmp_path, league_config, advisor_pack)
    for seq, player in enumerate((uid(1), uid(8), *(uid(i) for i in range(10, 26))), 1):
        submit(*saved, 'pick_confirmed', f'test-{seq}', seq - 1, seq, '04', player)
        if seq == 2:
            result = advise(*saved, position='QB')
            assert [row['player_uid'] for row in result['ranked']] == [uid(9)]
    result = advise(*saved)
    assert result['owner_roster']['remaining_slots'] == 0
    assert (result['status'], result['ranked'], result['unranked']) == ('roster_full', [], [])
    assert result['next_owned_pick_text'] == 'No later pick'


def test_final_turn_has_no_label_and_complete_board_is_distinct(tmp_path, league_config, advisor_pack):
    league_config['teams'] = [{'team_id': '04', 'is_me': True, 'name': 'Solo test'}]
    league_config.update(snake_order=['04'], rounds=1, trades=[])
    saved = start(tmp_path, league_config, advisor_pack)
    result = advise(*saved)
    assert result['next_owned_pick_status'] == 'no_later_pick'
    assert all(row['availability_label'] is None for row in result['ranked'] + result['unranked'])
    submit(*saved, 'pick_confirmed', 'first', 0, 1, '04', uid(1))
    result = advise(*saved)
    assert result['status'] == 'draft_complete' and result['on_clock'] is None
    assert result['ranked_count'] == 0 and result['unranked_count'] == 0
    assert record_display(saved[0], result, 'end')['retried'] is False


def test_acknowledgment_migration_exact_payload_and_retry(saved):
    path = saved[0]
    phase_c = show_draft(*saved)
    result = advise(*saved, team='DET')
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('PRAGMA user_version').fetchone() == (1,)
        assert conn.execute('SELECT count(*) FROM recommendation_shown').fetchone() == (0,)
    assert record_display(path, result, 'display-1')['retried'] is False
    assert record_display(path, result, 'display-1')['retried'] is True
    assert show_draft(*saved) == phase_c
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('PRAGMA user_version').fetchone() == (2,)
        assert conn.execute('SELECT payload, pack_digest, version_id, label_rule_version, filters, after_seq, overall_pick FROM recommendation_shown').fetchall() == [
            (canonical_json(result), result['pack_digest'], result['version_id'], result['label_rule_version'], canonical_json(result['filters']), None, 1)
        ]
    before = path.read_bytes()
    with pytest.raises(RejectedDisplay, match='conflict'):
        record_display(path, advise(*saved), 'display-1')
    assert path.read_bytes() == before
    submit(*saved, 'pick_confirmed', 'draft-pick', 0, 1, '01', uid(1))
    assert record_display(path, result, 'display-1')['retried'] is True
    before = path.read_bytes()
    with pytest.raises(RejectedDisplay, match='stale'):
        record_display(path, result, 'display-2')
    assert path.read_bytes() == before


def test_failed_acknowledgment_rolls_back_migration(saved):
    path = saved[0]
    result = deepcopy(advise(*saved))
    result['on_clock']['overall_pick'] = 0
    before = path.read_bytes()
    with pytest.raises(sqlite3.IntegrityError):
        record_display(path, result, 'bad')
    assert path.read_bytes() == before
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('PRAGMA user_version').fetchone() == (1,)


def test_confirmation_can_commit_during_scoring(saved, monkeypatch):
    entered, release = Event(), Event()
    original = advisor.scoring_index

    def blocked(*args):
        entered.set()
        assert release.wait(10)
        return original(*args)

    monkeypatch.setattr(advisor, 'scoring_index', blocked)
    with ThreadPoolExecutor(max_workers=2) as executor:
        read = executor.submit(advise, *saved)
        try:
            assert entered.wait(5)
            confirmed = executor.submit(submit, *saved, 'pick_confirmed', 'during-read', 0, 1, '01', uid(1))
            assert confirmed.result(timeout=5)['seq'] == 1
        finally:
            release.set()
        result = read.result(timeout=5)
    assert result['after_seq'] == 0
    with pytest.raises(RejectedDisplay, match='stale'):
        record_display(saved[0], result, 'superseded')


def test_concurrent_identical_display_acknowledgments(saved):
    result = advise(*saved)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(record_display, saved[0], result, 'same-id') for _ in range(2)]
    assert sorted(future.result()['retried'] for future in futures) == [False, True]


def test_cli_prints_exact_acknowledged_board(saved):
    path, draft, pack = saved
    command = [sys.executable, '-m', 'draftcompass.advise', '--workspace', str(path),
               '--draft', draft, '--pack', str(pack), '--position', 'RB', '--select', uid(2)]
    read = subprocess.run(command, check=True, capture_output=True)
    written = subprocess.run([*command, '--record', 'cli-1'], check=True, capture_output=True)
    assert written.stdout == read.stdout
    board = json.loads(written.stdout)
    assert board['selection']['player']['player_uid'] == uid(2)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT payload FROM recommendation_shown WHERE shown_id = 'cli-1'").fetchone() == (canonical_json(board),)
