"""Derive the approved MFL-style OPA/STPA game facts from a pinned scoring ledger."""

from collections import Counter
import csv
from dataclasses import asdict, dataclass
import gzip
import io

from .inputs import DataError, csv_table, integer, json_line, required, sha256
from .registry import team_code


SOURCE_ID = 'dc.dst_points_allowed'
RULE_VERSION = 'mfl-opa-stpa-v1'
OTHER_OFFENSE_POLICY = 'exclude-non-pass-rush-offensive-td'
OPA = 'offense'
STPA = 'kick_punt_return'
OTHER_OFFENSE = 'other_offensive_td'
OTHER_RETURN = 'defense_or_other_return'
SAFETY = 'safety'
DEFENSIVE_TRY = 'defensive_try_return'
CATEGORIES = (OPA, STPA, OTHER_OFFENSE, OTHER_RETURN, SAFETY, DEFENSIVE_TRY)
SCHEDULE_TYPES = {'REG': 'REG', 'WC': 'POST', 'DIV': 'POST', 'CON': 'POST', 'SB': 'POST'}
PBP_COLUMNS = (
    'season', 'season_type', 'week', 'game_id', 'play_id', 'home_team', 'away_team', 'total_home_score',
    'total_away_score', 'posteam', 'play_type', 'td_team', 'touchdown', 'pass_touchdown', 'rush_touchdown',
    'return_touchdown', 'punt_attempt', 'kickoff_attempt', 'punt_blocked', 'own_kickoff_recovery_td',
    'punt_returner_player_id', 'kickoff_returner_player_id', 'field_goal_result', 'extra_point_attempt',
    'extra_point_result', 'two_point_attempt', 'two_point_conv_result', 'defensive_two_point_conv', 'safety',
    'fumble', 'replay_or_challenge_result',
)
SCHEDULE_COLUMNS = ('season', 'game_type', 'week', 'game_id', 'home_team', 'away_team', 'home_score', 'away_score')


@dataclass(frozen=True)
class Game:
    game_id: str
    season_type: str
    week: int
    home: str
    away: str
    home_score: int
    away_score: int

    def team_games(self):
        return ((self.home, self.away, self.away_score), (self.away, self.home, self.home_score))


@dataclass(frozen=True)
class ScoringEvent:
    game_id: str
    play_id: int
    team: str
    points: int
    category: str
    touchdown_play: int | None

    @property
    def identity(self):
        return self.game_id, self.play_id, self.team


def schedule_games(raw, season):
    _, rows = csv_table(raw, SCHEDULE_COLUMNS)
    games = {}
    for row in rows:
        if integer(row['season'], 'schedule season', minimum=1920) != season:
            continue
        phase = SCHEDULE_TYPES.get(row['game_type'])
        if phase is None:
            raise DataError(f"Unsupported schedule game type: {row['game_type']!r}")
        if row['home_score'] in ('', 'NA') and row['away_score'] in ('', 'NA'):
            continue
        game_id = required(row['game_id'], 'schedule game ID')
        game = Game(game_id, phase, integer(row['week'], 'schedule week', minimum=1),
                    team_code(row['home_team']), team_code(row['away_team']),
                    integer(row['home_score'], 'final home score'), integer(row['away_score'], 'final away score'))
        if game.home == game.away or game_id in games:
            raise DataError(f'Invalid or duplicate schedule matchup: {game_id}')
        games[game_id] = game
    if not games:
        raise DataError(f'The pinned schedule has no final scores for {season}')
    return games


def is_set(row, key):
    return row[key] in ('1', '1.0')


def is_present(value):
    return value not in ('', 'NA', None)


def event_category(row, team, points):
    possession = team_code(row['posteam']) if is_present(row['posteam']) else None
    if points == 6 and is_set(row, 'touchdown'):
        if not is_present(row['td_team']) or team_code(row['td_team']) != team:
            return None
        if team == possession and (is_set(row, 'pass_touchdown') or is_set(row, 'rush_touchdown')):
            return OPA
        punt_return = is_set(row, 'punt_attempt') and is_present(row['punt_returner_player_id']) and not is_set(row, 'punt_blocked')
        kickoff_return = (is_set(row, 'kickoff_attempt') and is_present(row['kickoff_returner_player_id'])
                          and not is_set(row, 'own_kickoff_recovery_td'))
        if is_set(row, 'return_touchdown') and (punt_return or kickoff_return):
            return STPA
        if row['play_type'] in ('punt', 'kickoff', 'field_goal') or (possession and team != possession):
            return OTHER_RETURN
        if team == possession and is_set(row, 'fumble'):
            return OTHER_OFFENSE
    if points == 3 and team == possession and row['field_goal_result'] == 'made':
        return OPA
    if points == 2 and is_set(row, 'defensive_two_point_conv'):
        return DEFENSIVE_TRY
    if points == 2 and is_set(row, 'safety'):
        return SAFETY
    return None


def ordinary_try(row):
    return (is_set(row, 'extra_point_attempt') or is_set(row, 'two_point_attempt')) and not is_set(row, 'defensive_two_point_conv')


def event_for_play(row, game, play_id, team, points, touchdown):
    if ordinary_try(row) and points in (0, 1, 2):
        successful = (points == 1 and row['extra_point_result'] == 'good') or (
            points == 2 and row['two_point_conv_result'] == 'success'
        )
        failed = points == 0 and (row['extra_point_result'] in ('failed', 'blocked') or row['two_point_conv_result'] == 'failure')
        if (successful or failed) and touchdown is not None:
            return ScoringEvent(game.game_id, play_id, team, points, touchdown.category, touchdown.play_id)
        return None
    category = event_category(row, team, points)
    return ScoringEvent(game.game_id, play_id, team, points, category, None) if category else None


def play_ledger(raw, games, season, report):
    ledger = {}
    last_play = {}
    scores = {}
    awaiting_try = {}
    seen = {}
    report['duplicate_plays'] = 0
    report['nullified_plays'] = 0
    report['out_of_order_play_ids'] = 0
    report['unclassified'] = []
    try:
        stream = io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(raw)), encoding='utf-8-sig', newline='')
        with stream:
            plays = csv.DictReader(stream)
            missing = set(PBP_COLUMNS) - set(plays.fieldnames or ())
            if missing:
                raise DataError(f"Play-by-play is missing columns: {', '.join(sorted(missing))}")
            for row in plays:
                if integer(row['season'], 'play-by-play season', minimum=1920) != season:
                    raise DataError(f'The pinned play-by-play file contains a season other than {season}')
                game_id = required(row['game_id'], 'play game ID')
                game = games.get(game_id)
                if game is None:
                    raise DataError(f'Play-by-play game missing from final-score schedule: {game_id}')
                play_id = integer(row['play_id'], 'play ID')
                key = game_id, play_id
                evidence = tuple(row[name] for name in PBP_COLUMNS)
                if key in seen:
                    if seen[key] != evidence:
                        raise DataError(f'Conflicting duplicate play: {game_id} / {play_id}')
                    report['duplicate_plays'] += 1
                    continue
                seen[key] = evidence
                # The feed's row order drives its running scoreboard. A play
                # ID identifies the row but need not increase at period ends.
                if play_id < last_play.get(game_id, -1):
                    report['out_of_order_play_ids'] += 1
                last_play[game_id] = play_id
                matchup = row['season_type'], integer(row['week'], 'play week', minimum=1), team_code(row['home_team']), team_code(row['away_team'])
                if matchup != (game.season_type, game.week, game.home, game.away):
                    raise DataError(f'Play-by-play matchup disagrees with schedule: {game_id}')
                add_play(row, game, play_id, ledger, scores, awaiting_try, report)
    except (EOFError, gzip.BadGzipFile, UnicodeError) as error:
        raise DataError('Invalid compressed play-by-play file') from error
    return ledger, scores


def add_play(row, game, play_id, ledger, scores, awaiting_try, report):
    previous = scores.get(game.game_id, (0, 0))
    raw_scores = row['total_home_score'], row['total_away_score']
    if not all(is_present(value) for value in raw_scores):
        report['unclassified'].append({'game': game.game_id, 'play': play_id, 'reason': 'missing_scoreboard'})
        return
    current = tuple(integer(value, 'play scoreboard') for value in raw_scores)
    changes = [(team, after - before) for team, before, after in zip((game.home, game.away), previous, current) if before != after]
    scores[game.game_id] = current
    if not changes and row['play_type'] == 'no_play':
        report['nullified_plays'] += 1
        return
    if not changes and ordinary_try(row):
        if row['extra_point_result'] in ('failed', 'blocked') or row['two_point_conv_result'] == 'failure':
            team = team_code(row['posteam']) if is_present(row['posteam']) else None
            changes = [(team, 0)]
    for team, points in changes:
        # A correction that rewrites the running scoreboard cannot be inferred
        # safely from an amount alone. It must be reviewed as missing evidence.
        touchdown_key = game.game_id, team
        event = event_for_play(row, game, play_id, team, points, awaiting_try.get(touchdown_key)) if team else None
        if event is None:
            report['unclassified'].append({'game': game.game_id, 'play': play_id, 'team': team, 'points': points})
            continue
        ledger[event.identity] = event
        if points == 6:
            awaiting_try[touchdown_key] = event
        elif event.touchdown_play is not None:
            awaiting_try.pop(touchdown_key)
        elif event.category == DEFENSIVE_TRY:
            opponent = game.away if team == game.home else game.home
            awaiting_try.pop((game.game_id, opponent), None)


def game_facts(games, ledger, scores, report):
    points = Counter()
    categories = Counter()
    for event in ledger.values():
        points[event.game_id, event.team, event.category] += event.points
        categories[event.category] += event.points
    report['category_points'] = {category: categories[category] for category in CATEGORIES}
    report['events'] = len(ledger)
    report['point_ledger'] = [{**asdict(event), 'rule_version': RULE_VERSION} for event in ledger.values()]
    report['reconciliation_mismatches'] = []
    coverage = Counter()
    facts = []
    for game in games.values():
        coverage[game.season_type] += 2
        for team, opponent, final in game.team_games():
            total = sum(points[game.game_id, opponent, category] for category in CATEGORIES)
            if game.game_id not in scores or final != total:
                report['reconciliation_mismatches'].append({'game': game.game_id, 'team': team, 'expected': final, 'classified': total})
            facts.append((game, team, opponent, points[game.game_id, opponent, OPA], points[game.game_id, opponent, STPA]))
    report['team_games'] = dict(coverage)
    return facts


def populate_dst_points(conn, pbp_input, schedule_input, season, report):
    games = schedule_games(schedule_input[2], season)
    ledger, scores = play_ledger(pbp_input[2], games, season, report)
    facts = game_facts(games, ledger, scores, report)
    expected = {(f'nflverse:{game.game_id}', team, opponent, game.season_type, game.week)
                for game, team, opponent, _, _ in facts}
    pack_rows = set(conn.execute("""
        SELECT DISTINCT game_id, team, opponent, season_type, week
        FROM player_game_stat WHERE season = ? AND player_uid LIKE 'dst-%'
    """, (season,)))
    report['team_week_parity'] = {'missing': sorted(expected - pack_rows), 'extra': sorted(pack_rows - expected)}
    if report['unclassified'] or report['reconciliation_mismatches'] or expected != pack_rows:
        raise DataError('DST scoring evidence failed event classification, final-score reconciliation, or weekly matchup parity')
    pins = {
        'rule_version': RULE_VERSION, 'other_offense_policy': OTHER_OFFENSE_POLICY,
        'pbp_sha256': pbp_input[1]['file_sha256'], 'schedule_sha256': schedule_input[1]['file_sha256'],
    }
    dataset = f'{SOURCE_ID}@{sha256(json_line(pins))[:12]}'
    report.update(pins, dataset=dataset)
    conn.execute('INSERT INTO stat_dataset VALUES (?, ?, ?, ?)', (dataset, SOURCE_ID, season, pins['pbp_sha256']))
    conn.executemany("INSERT INTO pack_input VALUES ('pending', ?, ?)", (
        ('stat_dataset', dataset),
        ('derived_rule', f'{dataset}:{RULE_VERSION}:{OTHER_OFFENSE_POLICY}'),
    ))
    conn.executemany('INSERT INTO stat_definition VALUES (?, ?, ?, 1, ?)', (
        ('opa', 'Offensive points allowed', 'points', 'team_defense'),
        ('stpa', 'Special-teams points allowed', 'points', 'team_defense'),
    ))
    conn.executemany('INSERT INTO player_game_stat VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (
        (dataset, f'dst-{team}', f'nflverse:{game.game_id}', season, game.season_type, game.week, team, opponent, code, str(value))
        for game, team, opponent, opa, stpa in facts for code, value in (('opa', opa), ('stpa', stpa))
    ))
