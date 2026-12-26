"""Portable local snapshots. Only publish a folder after every replay succeeds."""

from contextlib import closing, contextmanager
from datetime import datetime
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4

from draftcompass.app.controller import DraftController, InvalidRequest
from draftcompass.app.version import app_version
from draftcompass.data.inputs import DataError
from draftcompass.data.pack import PackSnapshot
from draftcompass.draft.replay import show_draft
from draftcompass.league.workspace import workspace

MANIFEST = 'draftcompass-backup.json'
WORKSPACE = 'workspace.sqlite'
PACK_FILE = re.compile(r'datapack-(dp-[a-f0-9]{12})\.sqlite')


def require(condition):
    if not condition:
        raise DataError('Incomplete or inconsistent DraftCompass backup')


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def fingerprint(value):
    return sha256(encode(value)).hexdigest()


def hash_file(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def snapshot(source, target):
    with closing(sqlite3.connect(target)) as db:
        source.backup(db)
        # A transported snapshot must not need a sidecar or a writable source.
        db.execute('PRAGMA journal_mode=DELETE')


def inventory(path):
    with workspace(path) as db:
        require(db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok')
        require(db.execute('PRAGMA foreign_key_check').fetchone() is None)
        db.execute('SELECT version_id, league_name, season FROM league_config_version LIMIT 0')
        groups = {}
        for draft, pin in db.execute('SELECT draft_id, pack_id FROM draft ORDER BY draft_id'):
            require(isinstance(pin, str) and re.fullmatch(r'dp-[a-f0-9]{12}', pin))
            groups.setdefault(pin, []).append(draft)
        return groups


def evidence(path, drafts, pack):
    results = {}
    with workspace(path) as db:
        for draft in drafts:
            state = show_draft(path, draft, pack)
            displays = sha256()
            for row in db.execute('SELECT * FROM recommendation_shown WHERE draft_id=? ORDER BY shown_id', (draft,)):
                displays.update(encode(tuple(row)) + b'\n')
            with closing(DraftController(path, draft, pack)) as controller:
                view = controller.board(controller.session_id, {'team': None, 'position': None})
            results[draft] = {
                'state': fingerprint(state),  # Includes picks, every roster and the available pool.
                'board_version': view['board']['board_version'],
                'board': fingerprint(view['board']),
                'displays': displays.hexdigest(),
            }
    return results


def inspect_copy(folder, version):
    path = folder / WORKSPACE
    hashes = {WORKSPACE: hash_file(path)}
    results = {}
    for pin, drafts in inventory(path).items():
        file = folder / 'packs' / f'datapack-{pin}.sqlite'
        hashes[file.relative_to(folder).as_posix()] = hash_file(file)
        with closing(PackSnapshot(file)) as pack:
            results.update(evidence(path, drafts, pack))
    return dict(format=1, app_version=version, files=hashes, drafts=results)


@contextmanager
def staged(parent, kind):
    parent = Path(parent)
    require(parent.is_dir())
    stamp = datetime.now().strftime('%Y-%m-%d_%H%M%S')
    final = parent / f'DraftCompass-{kind}-{stamp}-{uuid4().hex[:12]}'
    with TemporaryDirectory(dir=parent, prefix='.draftcompass-partial-') as tmp:
        folder = Path(tmp) / 'pending'
        (folder / 'packs').mkdir(parents=True)
        yield folder, final
        require(not final.exists() and not final.is_symlink())
        folder.rename(final)


def back_up(path, packs, parent):
    with staged(parent, 'backup') as (folder, final):
        frozen = folder / WORKSPACE
        with workspace(path) as db:
            snapshot(db, frozen)
        # Both the reference and the replay use this immutable point in time.
        reference = {}
        for pin, drafts in inventory(frozen).items():
            if pin not in packs or not packs[pin].is_file():
                raise InvalidRequest(f'Backup needs {pin}. Choose that data pack and try again.')
            with closing(PackSnapshot(packs[pin])) as pack:
                reference.update(evidence(frozen, drafts, pack))
                snapshot(pack.db, folder / 'packs' / f'datapack-{pin}.sqlite')
        manifest = inspect_copy(folder, app_version())
        require(reference == manifest['drafts'])
        (folder / MANIFEST).write_bytes(encode(manifest))
        (folder / 'manifest.sha256').write_text(fingerprint(manifest), encoding='ascii')
    return final


def plain(path):
    require(not path.is_symlink() and not path.is_junction())
    return path


def check_location(path):
    for ancestor in (path, *path.parents):
        require(not ancestor.name.startswith('.draftcompass-partial-'))


def contents(folder):
    return [p for p in folder.iterdir()
            if not (p.name.lower() in ('desktop.ini', 'thumbs.db') and p.is_file() and not p.is_symlink())]


def compare_manifest(actual, saved):
    require(isinstance(saved.get('drafts'), dict))
    skipped = False
    for draft, current in actual['drafts'].items():
        prior = saved['drafts'].get(draft)
        require(isinstance(prior, dict))
        # Early format-1 backups predate the explicit board version.
        prior.setdefault('board_version', 1)
        require(type(prior['board_version']) is int and prior['board_version'] > 0)
        require(isinstance(prior.get('board'), str) and re.fullmatch('[a-f0-9]{64}', prior['board']))
        if prior['board_version'] != current['board_version']:
            skipped = True
            for key in ('board', 'board_version'):
                del prior[key], current[key]
    require(encode(actual) == encode(saved))
    return skipped


def restore(source, parent, *, notices=None):
    source = plain(Path(source))
    check_location(source.resolve())
    require({p.name for p in contents(source)} == {WORKSPACE, 'packs', MANIFEST, 'manifest.sha256'})
    raw = plain(source / MANIFEST).read_bytes()
    require(sha256(raw).hexdigest().encode('ascii') == plain(source / 'manifest.sha256').read_bytes())
    try:
        manifest = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise DataError('Invalid backup manifest') from error
    require(encode(manifest) == raw)
    require(isinstance(manifest, dict) and isinstance(manifest.get('app_version'), str))
    require(re.fullmatch(r'\d+\.\d+\.\d+', manifest['app_version']) and isinstance(manifest.get('files'), dict))
    with staged(parent, 'restored') as (folder, final):
        files = [plain(source / WORKSPACE)]
        for file in contents(plain(source / 'packs')):
            require(PACK_FILE.fullmatch(file.name))
            files.append(plain(file))
        require({f.relative_to(source).as_posix() for f in files} == set(manifest["files"]))
        # Never interpret a manifest key as a filesystem path.
        for file in files:
            require(file.is_file())
            relative = file.relative_to(source)
            copy = folder / relative
            shutil.copyfile(file, copy)
            require(hash_file(copy) == manifest['files'].get(relative.as_posix()))
        skipped = compare_manifest(inspect_copy(folder, manifest['app_version']), manifest)
    if skipped and notices is not None:
        notices.append('Board comparison skipped for changed board formats. Picks, rosters, pool and displays verified.')
    return final
