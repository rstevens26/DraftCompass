from pathlib import Path
from runpy import run_path

import pytest


upgrade_plan = run_path(str(Path(__file__).resolve().parents[2] / 'tools/windows_upgrade_plan.py'))


def test_upgrade_plan_checks_the_exact_payload_difference():
    reviewed = {
        'previous_version': '0.4.0',
        'previous_paths': ['DraftCompass.exe', r'_internal\old.dll'],
        'remove': [r'_internal\old.dll'],
    }
    paths = ['DraftCompass.exe', r'_internal\new.dll']
    plan, checks = upgrade_plan['render_plan']('0.5.0', paths, reviewed)
    assert 'PriorManagedVersion "0.4.0"' in plan
    assert r'Type: files; Name: "{app}\_internal\old.dll"' in plan
    assert r"CheckOwnedFile('_internal\old.dll');" in checks
    assert 'new.dll' not in plan
    with pytest.raises(ValueError, match='Missing'):
        upgrade_plan['render_plan']('0.5.0', paths, {**reviewed, 'remove': []})
    with pytest.raises(ValueError, match='Extra'):
        upgrade_plan['render_plan']('0.5.0', paths, {**reviewed, 'remove': ['DraftCompass.exe']})
    with pytest.raises(ValueError, match='newer than 0.3.0'):
        upgrade_plan['render_plan']('0.5.0', paths, {**reviewed, 'previous_version': '0.3.0'})


@pytest.mark.parametrize('path', [r'..\file', r'C:\file', r'old\..\file', r'old\*.dll',
                                 'file:stream', 'file.', r'aux\file', 'unins000.dat', 'a; b'])
def test_ambiguous_or_special_windows_paths_are_rejected(path):
    with pytest.raises(ValueError, match='Unsafe'):
        upgrade_plan['path_index']([path])


def test_paths_are_compared_case_insensitively():
    with pytest.raises(ValueError, match='Duplicate'):
        upgrade_plan['path_index'](['plugin.dll', 'Plugin.dll'])
    plan, _ = upgrade_plan['render_plan']('0.5.0', ['plugin.dll'], {
        'previous_version': '0.4.0', 'previous_paths': ['Plugin.dll'], 'remove': [],
    })
    assert 'Type: files' not in plan


def test_directory_cleanup_is_empty_only_deepest_first_and_after_files():
    old = r'_internal\draftcompass-0.5.0.dist-info'
    legacy = r'_internal\draftcompass-0.4.0.dist-info'
    removed = [old + r'\licenses\LICENSE', old + r'\METADATA', r'_internal\kept\old.dll']
    reviewed = {
        'previous_version': '0.5.0', 'previous_paths': removed, 'remove': removed,
        'legacy_empty_dirs': [legacy],
    }
    plan, checks = upgrade_plan['render_plan']('0.5.1', [r'_INTERNAL\Kept\new.dll'], reviewed)
    directories = [line for line in plan.splitlines() if line.startswith('Type: dirifempty;')]
    assert plan.rindex('Type: files;') < plan.index('Type: dirifempty;')
    assert len(directories) == 3
    for line, name in zip(directories, [old + r'\licenses', legacy, old], strict=True):
        assert line == f'Type: dirifempty; Name: "{{app}}\\{name}"; Check: RemoveEmptyDirectory(\'{name}\')'
        assert f"CheckOwnedPath('{name}', True);" in checks
    assert 'filesandordirs' not in plan


def test_legacy_cleanup_cannot_target_an_arbitrary_directory_or_clean_install():
    legacy = r'_internal\draftcompass-0.4.0.dist-info'
    reviewed = {'previous_version': '0.5.0', 'previous_paths': ['app.exe'], 'remove': []}
    for name in ['personal', r'_internal\..\personal', r'_internal\draftcompass-0.5.1.dist-info']:
        with pytest.raises(ValueError):
            upgrade_plan['render_plan']('0.5.1', ['app.exe'], {**reviewed, 'legacy_empty_dirs': [name]})
    reviewed['legacy_empty_dirs'] = [legacy]
    plan, _ = upgrade_plan['render_plan']('0.5.1', ['app.exe', legacy + r'\file'], reviewed)
    assert 'dirifempty' not in plan
    with pytest.raises(ValueError, match='clean-reinstall'):
        upgrade_plan['render_plan']('0.5.1', ['app.exe'], {
            **reviewed, 'previous_version': None, 'previous_paths': [],
        })
