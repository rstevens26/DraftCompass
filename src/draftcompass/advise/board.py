"""Assemble a deterministic advisor board from the pinned draft and pack."""

from collections import OrderedDict
from decimal import Decimal
from threading import Lock

from draftcompass.data.export import mockup_stats
from draftcompass.data.inputs import DataError
from draftcompass.data.pack import published_availability
from draftcompass.data.registry import POSITIONS, position_code, team_code
from draftcompass.data.team_history import current_observations
from draftcompass.draft.replay import board_from_pack, draft_events, draft_pack, draft_row, replay_events
from draftcompass.league.config import load_config, score_config_pack
from draftcompass.league.rules import decimal_string
from draftcompass.league.workspace import workspace

SCORING_SEASON = 2025
LABEL_RULE_VERSION = 'point-adp-band-v1'
BOARD_VERSION = 1
RANKED_LIMIT = 5
SCORE_CACHE = OrderedDict()
SCORE_LOCK = Lock()


def scoring_index(draft, config, pack):
    # The pack digest and the config ID commit to all inputs to Phase C scoring.
    key = (draft['pack_digest'], draft['version_id'], SCORING_SEASON)
    with SCORE_LOCK:
        if key in SCORE_CACHE:
            SCORE_CACHE.move_to_end(key)
            return SCORE_CACHE[key]
    scored = score_config_pack(config, pack, SCORING_SEASON, 'REG')['players']
    rows = {
        row['player_uid']: (row['points'], 'complete' if row['status'] == 'exact' and
                            all(game['status'] == 'exact' for game in row['games']) else 'partial')
        for row in scored
    }
    with SCORE_LOCK:
        SCORE_CACHE[key] = rows
        SCORE_CACHE.move_to_end(key)
        if len(SCORE_CACHE) > 4:
            SCORE_CACHE.popitem(last=False)
    return rows


def next_owned_turn(config, current, owner):
    if current is None:
        return None
    return next((slot['overall_pick'] for slot in config['order'][current['overall_pick']:]
                 if slot['current_team_id'] == owner), None)


def label_for(adp, next_pick):
    if adp is None or next_pick is None:
        return None
    width = max(Decimal('3'), Decimal(next_pick) * Decimal('0.15'))
    point = Decimal(adp)
    if point < next_pick - width:
        return 'Likely gone'
    if point > next_pick + width:
        return 'Likely there'
    return 'Toss-up'


def adp_data(pack):
    row = pack.execute('SELECT * FROM adp_snapshot').fetchone()
    columns = ('snapshot_id', 'source_id', 'platform', 'scoring_format', 'team_count', 'observed_at',
               'window_start', 'window_end', 'sample_size', 'file_sha256')
    snapshot = dict(zip(columns, row, strict=True))
    evidence = published_availability(pack)
    source_url = pack.execute('SELECT url FROM source_file WHERE file_sha256 = ?', (snapshot['file_sha256'],)).fetchone()[0]
    snapshot.update(source_url=source_url, evidence_kind=evidence['evidence_kind'], evidence_ref=evidence['evidence_ref'])
    ranked = {
        uid: (rank, adp, name, team_code(team)) for uid, rank, adp, name, team in pack.execute('''
            SELECT player_uid, source_rank, adp, src_name, src_team FROM adp_entry ORDER BY source_rank
        ''')
    }
    return snapshot, ranked


def known_teams(pack):
    teams = {}
    cutoff = pack.execute("SELECT input_id FROM pack_input WHERE input_kind = 'roster_cutoff'").fetchone()
    if cutoff:
        for uid, team, season, week, game_type, observed_on, date_basis in current_observations(pack, cutoff[0]):
            history = {
                'season': season, 'week': week, 'game_type': game_type, 'observed_on': observed_on,
                'date_basis': date_basis, 'text': f'As of {season} week {week}, approx. {observed_on}',
            }
            teams.setdefault(uid, (team, 'pack_team_history', history))
    else:
        for uid, team in pack.execute('SELECT player_uid, team FROM player_team ORDER BY valid_from DESC, player_uid'):
            teams.setdefault(uid, (team, 'pack_team_history', None))
    teams.update({uid: (team, 'team_defense', None) for uid, team in pack.execute('''
        SELECT player_uid, nfl_team FROM player WHERE nfl_team IS NOT NULL
    ''')})
    return teams


def candidate(uid, players, adp, teams, scoring, next_pick):
    name, position = players[uid]
    rank, point, history = None, None, None
    if uid in adp:
        rank, point, name, team = adp[uid]
        team_source = 'adp_snapshot'
    else:
        team, team_source, history = teams.get(uid, (None, None, None))
    points, coverage = scoring.get(uid, (None, 'no_games'))
    label = label_for(point, next_pick)
    result = {
        'player_uid': uid, 'name': name, 'position': position, 'nfl_team': team, 'team_source': team_source,
        'adp_rank': rank, 'adp': point, 'ranking_status': 'ranked' if rank is not None else 'unranked',
        'ranking_reason': {'evidence_type': 'fact', 'text': f'Overall market rank {rank} by ADP.' if rank is not None else 'No ADP'},
        'availability_label': label,
        'availability_evidence': {'evidence_type': 'likelihood', 'text': 'Based on point ADP and your next pick.'} if label else None,
        'league_points': {'season': SCORING_SEASON, 'season_type': 'REG', 'coverage': coverage, 'points': points},
    }
    if history is not None:
        result['team_history'] = history
    return result


def compare_selected(choice, ranked):
    position = choice['position']
    rank = choice['adp_rank']
    other = next((row for row in ranked if rank is not None and row['position'] == position and row['adp_rank'] > rank), None)
    if other is None:
        return {'status': 'no_comparison', 'text': 'No comparison'}
    gap = decimal_string(abs(Decimal(choice['adp']) - Decimal(other['adp'])), 'ADP gap')
    return {
        'status': 'compared', 'evidence_type': 'fact', 'player_uid': other['player_uid'],
        'name': other['name'], 'adp_rank': other['adp_rank'], 'adp': other['adp'], 'adp_gap': gap,
        'text': f"{choice['name']} ({choice['adp']}) and {other['name']} ({other['adp']}) are {gap} ADP apart.",
    }


def advise(path, draft_id, pack_path=None, *, team=None, position=None, selected=None, desktop=False, entry=False):
    normalized_team = team_code(team) if team is not None else None
    normalized_position = position_code(position) if position is not None else None
    if normalized_position is not None and normalized_position not in POSITIONS:
        raise DataError(f'Unknown position: {position!r}')
    # Only workspace reads happen in this transaction. A pick can commit while
    # the pack is verified, scored and rendered from these frozen inputs.
    with workspace(path) as conn:
        conn.execute('BEGIN')
        draft = draft_row(conn, draft_id)
        config = load_config(conn, draft['version_id'])
        events = draft_events(conn, draft_id).fetchall()
    with draft_pack(draft, pack_path) as pack:
        engine = board_from_pack(config, pack)
        board = replay_events(engine, draft_id, events).snapshot()
        snapshot, adp = adp_data(pack)
        teams = known_teams(pack)
        scoring = scoring_index(draft, config, pack)
        selected_stats = mockup_stats(pack, selected, engine.players[selected][1], SCORING_SEASON) if (
            desktop and selected in engine.players
        ) else None

    owners = {row['team_id']: row['name'] for row in config['teams']}
    owner = next(row['team_id'] for row in config['teams'] if row['is_me'])
    roster = board['rosters'][owner]
    remaining = config['active_roster_size'] - len(roster)
    current = board['next_pick']
    next_pick = next_owned_turn(config, current, owner)
    legal = set(board['available'])
    available = legal if current and (remaining > 0 or desktop) else set()

    def matching(uid):
        return uid in available and (normalized_position is None or normalized_position == engine.players[uid][1]) and (
            normalized_team is None or normalized_team == (adp[uid][3] if uid in adp else teams.get(uid, (None, None))[0])
        )

    ranked = [candidate(uid, engine.players, adp, teams, scoring, next_pick) for uid in adp if matching(uid)]
    unranked = [candidate(uid, engine.players, adp, teams, scoring, next_pick) for uid in sorted(available - adp.keys()) if matching(uid)]
    selection = None
    if selected is not None:
        if matching(selected) or (desktop and entry and selected in legal):
            selection = {'status': 'selected', 'player': candidate(selected, engine.players, adp, teams, scoring, next_pick)}
            selection['comparison'] = compare_selected(selection['player'], ranked)
        else:
            status = 'outside_filters' if selected in available else 'unavailable'
            selection = {'status': status, 'player_uid': selected}

    shown = ranked[:RANKED_LIMIT] if remaining > 0 else []
    on_clock = {**current, 'team_name': owners[current['team_id']],
                'round': config['order'][current['overall_pick'] - 1]['round']} if current else None
    if current is None:
        status = 'draft_complete'
    elif remaining == 0:
        status = 'roster_full'
    elif not ranked and not unranked:
        status = 'empty_filter'
    else:
        status = 'ready'
    result = {
        'board_version': BOARD_VERSION, 'label_rule_version': LABEL_RULE_VERSION,
        'draft_id': draft_id, 'pack_id': draft['pack_id'], 'pack_digest': draft['pack_digest'],
        'version_id': draft['version_id'], 'after_seq': board['last_seq'],
        'status': status, 'on_clock': on_clock,
        'owner_roster': {'team_id': owner, 'team_name': owners[owner], 'active_slots': config['active_roster_size'],
                         'remaining_slots': remaining,
                         'players': [{'player_uid': uid, 'name': engine.players[uid][0], 'position': engine.players[uid][1]}
                                     for uid in roster]},
        'next_owned_pick': next_pick, 'next_owned_pick_status': 'scheduled' if next_pick is not None else 'no_later_pick',
        'next_owned_pick_text': f'Pick {next_pick}' if next_pick is not None else 'No later pick',
        'ranking_method': 'ADP', 'adp_snapshot': snapshot, 'availability_basis': 'Point ADP only',
        'scoring_season': SCORING_SEASON, 'scoring_season_type': 'REG',
        'filters': {'team': normalized_team, 'position': normalized_position},
        'ranked_count': len(shown), 'further_ranked_count': len(ranked) - len(shown), 'ranked': shown,
        'unranked_count': len(unranked), 'unranked': unranked, 'selection': selection,
    }
    if desktop:
        result.update(desktop_context(config, board, owners, engine.players, ranked, selected_stats))
        result['entry_pool'] = [candidate(uid, engine.players, adp, teams, scoring, next_pick) for uid in sorted(legal)]
    return result


def desktop_context(config, board, owners, players, ranked, selected_stats):
    picks = board['picks']
    current = board['next_pick']
    deck = config['order'][len(picks) + 1:len(picks) + 2]
    if deck:
        slot = deck[0]
        on_deck = {'overall_pick': slot['overall_pick'], 'team_name': owners[slot['current_team_id']]}
    else:
        on_deck = None
    history = [{**pick, 'name': players[pick['player_uid']][0], 'team_name': owners[pick['team_id']]} for pick in picks]
    return {
        'pick_history': history, 'ranked_all': ranked, 'eligible_positions': config['draft_positions'], 'on_deck': on_deck,
        'last_pick': {**picks[-1], 'name': players[picks[-1]['player_uid']][0]} if picks else None, 'pick_count': len(picks), 'selected_stats': selected_stats,
        'on_clock_remaining': config['active_roster_size'] - len(board['rosters'][current['team_id']]) if current else 0,
        'league_name': config['league_name'], 'league_season': config['season'], 'team_count': config['team_count'],
        'starter_total': config['starter_total'], 'ir_slots': config['ir_slots'],
    }
