"""Synthetic weekly observations, date cutoffs and player team intervals."""

from contextlib import closing
import csv
from datetime import date
import io
import sqlite3

import pytest

from draftcompass.advise.board import candidate, known_teams
from draftcompass.data import pack
from draftcompass.data.inputs import DataError
from draftcompass.data.registry import Registry
from draftcompass.data.team_history import (
    ROSTER_COLUMNS, WEEK_COLUMNS, populate_team_history, roster_observations, week_dates,
)


def csv_data(headers, rows):
    handle = io.StringIO(newline='')
    writer = csv.writer(handle, lineterminator='\n')
    writer.writerow(headers)
    writer.writerows(rows)
    return handle.getvalue().encode()


@pytest.fixture
def roster_data():
    schedule = csv_data(WEEK_COLUMNS, [
        (2025, 1, 'REG', '2025-09-06', 17, 10), (2025, 1, 'REG', '2025-09-08', 16, 17),
        (2025, 2, 'REG', '2025-09-15', 10, 7), (2025, 3, 'REG', '2025-09-22', 0, 0),
        (2025, 4, 'REG', '2025-09-29', 7, 24), (2025, 19, 'WC', '2026-01-12', 14, 17),
        (2025, 22, 'SB', '2026-02-08', 17, 14),
    ])
    old = (2025, 1, 'REG', 'fictional-old', 'LA', 'ACT')
    rosters = csv_data(ROSTER_COLUMNS, [
        old, old, (2025, 3, 'REG', 'fictional-new', 'DET', 'ACT'),
        (2025, 4, 'REG', 'fictional-new', 'DET', 'CUT'), (2025, 19, 'WC', 'fictional-new', 'DET', 'ACT'),
        (2025, 2, 'REG', 'unknown-identity', 'DET', 'ACT'), (2025, 11, 'REG', 'undated-identity', 'DET', 'ACT'),
    ])
    registry = Registry({}, [], {'old': 'new'}, {
        ('gsis', 'fictional-old'): 'old', ('gsis', 'fictional-new'): 'new', ('gsis', 'undated-identity'): 'other',
    }, {})
    return schedule, rosters, registry


def populate(conn, roster_data, cutoff):
    schedule, rosters, registry = roster_data
    pack.initialize_schema(conn)
    conn.execute("INSERT INTO data_pack VALUES ('pending', '', '1', 'fixture', '2025-09-01')")
    conn.executemany("INSERT INTO nfl_team VALUES (?, ?)", [('LAR', 'Fictional LAR'), ('DET', 'Fictional DET')])
    conn.executemany("INSERT INTO player VALUES (?, 'player', ?, 'RB', NULL, NULL, NULL)", [(uid, uid) for uid in ('new', 'old', 'other')])
    conn.execute("INSERT INTO player_merge VALUES ('old', 'new')")
    conn.execute("INSERT INTO source_file VALUES (?, 'adp-fixture', 'urn:adp', NULL, 'synthetic', 0)", ('f' * 64,))
    conn.execute("INSERT INTO adp_snapshot VALUES ('fixture', 'adp-fixture', NULL, 'ppr', 12, NULL, NULL, NULL, NULL, ?)", ('f' * 64,))
    report = {}
    populate_team_history(conn, ('roster-fixture', {}, rosters), ('schedule-fixture', {}, schedule), registry, 2025, cutoff, report)
    return report


def test_approximate_dates_switch_bye_duplicate_merge_and_current_view(roster_data):
    with closing(sqlite3.connect(':memory:')) as conn:
        report = populate(conn, roster_data, '2025-09-24')
        assert report['date_basis'] == 'week_last_game'
        assert report['row_counts'] == {'duplicate_rows': 1, 'after_cutoff': 2, 'unresolved_rows': 1, 'undated_rows': 1}
        assert report['resolved_players'] == 1 and report['unknown_players'] == 1
        assert conn.execute('SELECT player_uid, team, valid_from, valid_to FROM player_team ORDER BY valid_from').fetchall() == [
            ('new', 'LAR', '2025-09-08', '2025-09-21'), ('new', 'DET', '2025-09-22', '2025-09-24'),
        ]
        assert conn.execute('SELECT game_type, date_basis FROM player_team_observation ORDER BY observed_on').fetchall() == [
            ('REG', 'week_last_game'), ('REG', 'week_last_game'),
        ]
        teams = known_teams(conn)
        choice = candidate('new', {'new': ('Sample player', 'RB')}, {}, teams, {}, 10)
        assert choice['nfl_team'] == 'DET'
        assert choice['team_history'] == {'season': 2025, 'week': 3, 'game_type': 'REG', 'observed_on': '2025-09-22',
                                          'date_basis': 'week_last_game', 'text': 'As of 2025 week 3, approx. 2025-09-22'}
        ranked = candidate('new', {'new': ('Sample player', 'RB')}, {'new': (1, '3.4', 'Sample player', 'LAR')}, teams, {}, 10)
        assert ranked['nfl_team'] == 'LAR' and 'team_history' not in ranked
        assert 'other' not in teams


def test_cut_postseason_expiry_and_explicit_cutoff(roster_data):
    with closing(sqlite3.connect(':memory:')) as conn:
        with pytest.raises(DataError, match='ADP observation date is unknown'):
            populate(conn, roster_data, None)
    with closing(sqlite3.connect(':memory:')) as conn:
        report = populate(conn, roster_data, '2025-09-29')
        assert report['row_counts']['unknown_affiliation_rows'] == 1
        assert report['resolved_players'] == 0
        assert not known_teams(conn)
    with closing(sqlite3.connect(':memory:')) as conn:
        report = populate(conn, roster_data, '2026-01-15')
        assert report['resolved_players'] == 1
        assert known_teams(conn)['new'][2]['game_type'] == 'WC'
    with closing(sqlite3.connect(':memory:')) as conn:
        report = populate(conn, roster_data, '2026-08-22')
        assert report['resolved_players'] == 0
        assert conn.execute('SELECT MAX(valid_to) FROM player_team').fetchone()[0] == '2026-02-08'
        assert not known_teams(conn)


def test_conflicting_same_date_rows_block_publication(roster_data):
    schedule, _, registry = roster_data
    conflicting = csv_data(ROSTER_COLUMNS, [
        (2025, 1, 'REG', 'fictional-old', 'LA', 'ACT'),
        (2025, 1, 'REG', 'fictional-new', 'DET', 'ACT'),
    ])
    report = {}
    with pytest.raises(DataError, match='Conflicting weekly teams'):
        roster_observations(conflicting, registry, week_dates(schedule, 2025), date(2025, 9, 9), 2025, report)
    assert report['conflict']['date'] == '2025-09-08'
