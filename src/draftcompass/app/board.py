"""Build one local, read-only board from a pinned draft."""

from collections import Counter
from contextlib import closing
import json

from draftcompass.data.export import mockup_players
from draftcompass.data.inputs import DataError
from draftcompass.data.pack import open_pack, published_availability
from draftcompass.draft.replay import show_draft
from draftcompass.league.config import load_config
from draftcompass.league.workspace import workspace

ARCHIVED_ADP_SHA = 'c331c1c2c8c2d97ece1a8d3adc4e8ff6294c0025ff4f061fcbfd7590348c0efc'
PLACEHOLDER = '<script id="draft-data" type="application/json">DRAFTCOMPASS_PAYLOAD</script>'
DISABLED_CONFIRM = '<button class="control primary" id="confirm-pick" type="button" disabled>'
ESCAPE_SCRIPT = {ord(char): f'\\u{ord(char):04x}' for char in '<>&\u2028\u2029'}


def load_board(workspace_path, draft_id, pack_path):
    draft = show_draft(workspace_path, draft_id, pack_path)
    with workspace(workspace_path) as conn:
        config = load_config(conn, draft['version_id'])
        digest = conn.execute('SELECT pack_digest FROM draft WHERE draft_id = ?', (draft_id,)).fetchone()[0]
    with closing(open_pack(pack_path, digest)) as pack:
        evidence = published_availability(pack)
        archived = evidence['file_sha256'] == ARCHIVED_ADP_SHA
        synthetic = pack.execute('SELECT source_id FROM adp_snapshot').fetchone()[0] == 'synthetic'
        stats_season = config['season'] - 1
        available = set(draft['available']) if draft['next_pick'] else set()
        players = [player for player in mockup_players(pack, match_archived=archived, include_uid=True, season=stats_season)
                   if player['uid'] in available]
        identities = {uid: (name, position) for uid, name, position in pack.execute(
            'SELECT player_uid, display_name, position FROM player'
        )}
    teams = {team['team_id']: team['name'] for team in config['teams']}
    mine = next(team['team_id'] for team in config['teams'] if team['is_me'])
    slots = config['order']
    picks = draft['picks']
    current = draft['next_pick']
    owned = [slot['overall_pick'] for slot in slots[len(picks) + 1:] if slot['current_team_id'] == mine]
    gap = owned[0] - len(picks) - 2 if owned else None
    roster = draft['rosters'][mine]
    roster_positions = Counter(identities[uid][1] for uid in roster)
    adp_note = ' (synthetic demo)' if synthetic else ' (archived August 2026)' if archived else ' (pinned snapshot)'
    return {
        'leagueName': config['league_name'], 'season': config['season'], 'teamCount': config['team_count'],
        'pick': {'number': current['overall_pick'], 'owner': teams[current['team_id']], 'round': slots[len(picks)]['round']} if current else None,
        'onDeck': {'number': slots[len(picks) + 1]['overall_pick'], 'owner': teams[slots[len(picks) + 1]['current_team_id']]}
        if current and len(picks) + 1 < len(slots) else None,
        'nextOwned': owned[:2], 'picksBefore': gap, 'draftedCount': len(picks),
        'lastPick': identities[picks[-1]['player_uid']][0] if picks else None,
        'rosterSize': len(roster), 'positions': {position: roster_positions[position] for position in config['draft_positions']},
        'activeSlots': config['active_roster_size'], 'starters': config['starter_total'], 'irSlots': config['ir_slots'],
        'players': players, 'statsSeason': stats_season, 'adpLabel': f'Ranked by ADP{adp_note}',
    }


def render_board(template, data):
    if template.count(PLACEHOLDER) != 1 or template.count(DISABLED_CONFIRM) != 1:
        raise DataError('Invalid board assets. Re-extract the complete DraftCompass ZIP.')
    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).translate(ESCAPE_SCRIPT)
    return template.replace(PLACEHOLDER, PLACEHOLDER.replace('DRAFTCOMPASS_PAYLOAD', payload), 1)


def render_desktop(template, session_id, view):
    return render_board(template, {'session': session_id, 'view': view})


def render_start_page(template, startup_id):
    return render_board(template, {'startup': startup_id})
