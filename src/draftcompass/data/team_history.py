"""Derive approximate, cutoff-pinned team history from private weekly roster data."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from .dst_points import SCHEDULE_TYPES
from .inputs import DataError, csv_table, integer, text
from .registry import TEAM_ALIASES, TEAMS


DATE_BASIS = 'week_last_game'
ROSTER_POLICY = 'dated-roster-v1'
WEEK_COLUMNS = ('season', 'week', 'game_type', 'gameday', 'home_score', 'away_score')
ROSTER_COLUMNS = ('season', 'week', 'game_type', 'gsis_id', 'team', 'status')
TEAM_LISTED_STATUSES = {'ACT', 'DEV', 'INA', 'RES', 'EXE'}


@dataclass(frozen=True)
class Observation:
    team: str | None
    observed_on: date
    season: int
    week: int
    game_type: str


def calendar_date(value, label):
    try:
        day = date.fromisoformat(value)
        if day.isoformat() != value:
            raise ValueError
        return day
    except (ValueError, TypeError) as error:
        raise DataError(f'{label} must be an ISO date (YYYY-MM-DD)') from error


def week_dates(raw, season):
    _, rows = csv_table(raw, WEEK_COLUMNS)
    weeks = {}
    for row in rows:
        if integer(row['season'], 'schedule season', minimum=1920) != season:
            continue
        game_type = text(row['game_type'])
        if game_type not in SCHEDULE_TYPES:
            raise DataError(f'Unsupported schedule game type: {game_type!r}')
        if row['home_score'] in ('', 'NA') or row['away_score'] in ('', 'NA'):
            continue
        day = calendar_date(row['gameday'], 'schedule game date')
        key = season, integer(row['week'], 'schedule week', minimum=1), game_type
        weeks[key] = max(day, weeks.get(key, day))
    if not weeks:
        raise DataError(f'The pinned schedule has no completed weeks for {season}')
    return weeks


def roster_observations(raw, registry, weeks, cutoff, season, report):
    _, rows = csv_table(raw, ROSTER_COLUMNS)
    observations = defaultdict(dict)
    counts = Counter()
    for row in rows:
        if integer(row['season'], 'roster season', minimum=1920) != season:
            raise DataError(f'The pinned weekly roster file contains a season other than {season}')
        week = integer(row['week'], 'roster week', minimum=1)
        game_type = text(row['game_type'])
        day = weeks.get((season, week, game_type))
        if day is None:
            counts['undated_rows'] += 1
            continue
        if day > cutoff:
            counts['after_cutoff'] += 1
            continue
        uid = registry.external_ids.get(('gsis', text(row['gsis_id'])))
        if not uid:
            counts['unresolved_rows'] += 1
            continue
        uid = registry.canonical(uid)
        code = text(row['team']).upper()
        team = TEAM_ALIASES.get(code, code)
        if team not in TEAMS or text(row['status']) not in TEAM_LISTED_STATUSES:
            counts['unknown_affiliation_rows'] += 1
            team = None
        observation = Observation(team, day, season, week, game_type)
        previous = observations[uid].get(day)
        if previous is not None:
            if previous.team != observation.team:
                report['conflict'] = {'player_uid': uid, 'date': day.isoformat(), 'teams': [previous.team, observation.team]}
                raise DataError(f'Conflicting weekly teams for {uid} on {day}')
            counts['duplicate_rows'] += 1
            # A repeated same-team row on one date should not depend on input order.
            if (previous.week, previous.game_type) <= (week, game_type):
                continue
        observations[uid][day] = observation
    report['row_counts'] = dict(counts)
    report['observations'] = sum(map(len, observations.values()))
    return observations


def team_intervals(observations, effective_end):
    for uid, dated in observations.items():
        prior_team = None
        start = None
        for day, observation in sorted(dated.items()):
            team = observation.team
            if team == prior_team:
                continue
            if prior_team is not None:
                yield uid, prior_team, start.isoformat(), (day - timedelta(days=1)).isoformat()
            start = day
            prior_team = team
        if prior_team is not None:
            yield uid, prior_team, start.isoformat(), effective_end.isoformat()


def populate_team_history(conn, roster_input, schedule_input, registry, season, cutoff_value, report):
    if cutoff_value is None:
        observed_at = conn.execute('SELECT observed_at FROM adp_snapshot').fetchone()[0]
        if observed_at is None:
            raise DataError('Team history needs --roster-as-of YYYY-MM-DD because the ADP observation date is unknown')
        # ADP timestamps are canonicalized to UTC before being placed in a pack.
        cutoff_value = observed_at[:10]
    cutoff = calendar_date(cutoff_value, 'Roster cutoff')
    weeks = week_dates(schedule_input[2], season)
    effective_end = min(cutoff, max(weeks.values()))
    observations = roster_observations(roster_input[2], registry, weeks, cutoff, season, report)
    intervals = list(team_intervals(observations, effective_end))
    source = roster_input[0]
    conn.executemany('INSERT INTO player_team VALUES (?, ?, ?, ?, ?)', (
        (*interval, source) for interval in intervals
    ))
    conn.executemany('INSERT INTO player_team_observation VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (
        (uid, observation.observed_on.isoformat(), observation.team, observation.season, observation.week,
         observation.game_type, DATE_BASIS, source)
        for uid, dated in observations.items() for observation in dated.values()
    ))
    conn.executemany("INSERT INTO pack_input VALUES ('pending', ?, ?)", (
        ('roster_cutoff', cutoff.isoformat()), ('derived_rule', ROSTER_POLICY),
    ))
    as_of = cutoff.isoformat()
    assigned = sum(start <= as_of <= end for _, _, start, end in intervals)
    count = conn.execute("""
        SELECT count(*) FROM player AS p WHERE p.kind = 'player'
        AND NOT EXISTS (SELECT 1 FROM player_merge WHERE old_uid = p.player_uid)
    """).fetchone()[0]
    report.update(cutoff=as_of, date_basis=DATE_BASIS, schedule_weeks=len(weeks), team_intervals=len(intervals),
                  resolved_players=assigned, unknown_players=count - assigned)


def current_observations(conn, cutoff):
    """The latest affiliation within each interval active at the pinned cutoff."""
    return conn.execute('''
        SELECT team.player_uid, team.team, obs.season, obs.week, obs.game_type, obs.observed_on, obs.date_basis
        FROM player_team AS team JOIN player_team_observation AS obs
          ON obs.player_uid = team.player_uid AND obs.team = team.team
        WHERE team.valid_from <= ? AND team.valid_to >= ?
          AND obs.observed_on BETWEEN team.valid_from AND ?
        ORDER BY team.player_uid, obs.observed_on DESC
    ''', (cutoff, cutoff, cutoff))
