"""Local timing evidence. Only bounded numeric fields and opaque IDs leave the bridge."""
import hashlib
import json
import re

from draftcompass.data.inputs import DataError, data_directory


def write_sample(draft_id, session, sample):
    keys = {'id', 'kind', 'stage', 'seq', 'display', 'start', 'paint', 'ready', 'retries'}
    if not isinstance(sample, dict) or sample.keys() != keys:
        raise DataError('Invalid timing fields')
    if (sample['kind'] not in ('open', 'confirm', 'undo', 'correct')
            or sample['stage'] not in ('click', 'ready', 'failed', 'timeout')
            or any(not isinstance(sample[k], str) or not re.fullmatch('[0-9a-f]{32}', sample[k])
                   for k in ('id', 'display'))
            or any(type(sample[k]) is not int or not 0 <= sample[k] < 2**53
                   for k in ('seq', 'start', 'retries'))
            or any(x is not None and (type(x) is not int or not 0 <= x <= 86400000)
                   for x in (sample['paint'], sample['ready']))):
        raise DataError('Invalid timing values')
    if sample['stage'] == 'ready' and (sample['paint'] is None or sample['ready'] is None
                                       or sample['ready'] < sample['paint']):
        raise DataError('Invalid timing order')
    folder = data_directory() / 'timing'
    folder.mkdir(parents=True, exist_ok=True)
    run = hashlib.sha256(draft_id.encode()).hexdigest()
    with (folder / f'{run}.jsonl').open('a', encoding='utf-8') as log:
        log.write(json.dumps(dict(sample, session=session, run=run)) + '\n')
