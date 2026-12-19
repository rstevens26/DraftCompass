"""Prepare and verify the app-owned fictional practice workspace."""

from contextlib import closing
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from draftcompass.data.inputs import DataError, json_line, read_json
from draftcompass.data.pack import open_pack
from draftcompass.draft.replay import new_draft
from draftcompass.league.config import import_config, load_config
from draftcompass.league.workspace import workspace


SAMPLE_LEAGUE_ID = 'draftcompass-fictional-practice'
OWNER_MARKER = 'draftcompass-fictional-practice-v1'


class SamplePractice:
    def __init__(self, root, assets):
        self.folder = Path(root).resolve() / 'sample-practice'
        self.assets = Path(assets)

    @property
    def present(self):
        return (self.folder / 'sample.json').is_file()

    @property
    def workspace_path(self):
        return self.folder / 'workspace.sqlite'

    @property
    def pack_path(self):
        return self.folder / 'pack.sqlite'

    def _check_folder(self):
        if self.folder.is_symlink() or self.folder.is_junction():
            raise DataError('The sample practice folder must be a local folder owned by DraftCompass.')

    def prepare(self, draft_id):
        self._check_folder()
        if self.folder.exists():
            return
        self.folder.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix='.sample-practice-', dir=self.folder.parent) as scratch:
            stage = Path(scratch) / 'sample-practice'
            stage.mkdir()
            pack = stage / self.pack_path.name
            copyfile(self.assets / 'sample-practice-pack.sqlite', pack)
            local_workspace = stage / self.workspace_path.name
            config = read_json(self.assets / 'sample-practice-config.json')
            if config.get('league_id') != SAMPLE_LEAGUE_ID:
                raise DataError('The bundled sample configuration is invalid.')
            version = import_config(local_workspace, config)['version_id']
            new_draft(local_workspace, version, pack, kind='practice', draft_id=draft_id)
            with closing(open_pack(pack)) as conn:
                digest = conn.execute('SELECT digest FROM data_pack').fetchone()[0]
            (stage / 'sample.json').write_bytes(json_line({'owner': OWNER_MARKER, 'config': version, 'pack_digest': digest}))
            self._check_folder()
            if not self.folder.exists():
                try:
                    stage.rename(self.folder)
                except OSError:
                    if not self.folder.exists():
                        raise

    def owned_metadata(self):
        self._check_folder()
        marker = self.folder / 'sample.json'
        lock = self.workspace_path.with_name(self.workspace_path.name + '.draftcompass.lock')
        paths = [marker, self.workspace_path, self.pack_path]
        if lock.exists() or lock.is_symlink() or lock.is_junction():
            paths.append(lock)
        if any(path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1 for path in paths):
            raise DataError('DraftCompass could not verify ownership of the sample practice files.')
        metadata = read_json(marker)
        if metadata.keys() != {'owner', 'config', 'pack_digest'} or metadata['owner'] != OWNER_MARKER:
            raise DataError('DraftCompass does not own this sample practice folder.')
        return metadata

    def draft(self, metadata, requested=None):
        version, digest = metadata['config'], metadata['pack_digest']
        with workspace(self.workspace_path) as conn:
            valid = load_config(conn, version)['league_id'] == SAMPLE_LEAGUE_ID
            rows = conn.execute('SELECT draft_id, version_id, pack_digest, kind FROM draft ORDER BY rowid DESC').fetchall()
        if not valid or not rows or any(tuple(row)[1:] != (version, digest, 'practice') for row in rows):
            raise DataError('The sample workspace contains an unexpected league or draft.')
        with closing(open_pack(self.pack_path, digest)):
            pass
        if requested is None:
            return rows[0]['draft_id']
        if not any(row['draft_id'] == requested for row in rows):
            new_draft(self.workspace_path, version, self.pack_path, kind='practice', draft_id=requested)
        return requested
