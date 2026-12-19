"""Generate exact Inno Setup file removals from reviewed Windows payload paths."""

import argparse
import json
from pathlib import Path
import re


LEGACY_VERSION = '0.3.0'
COMPONENT = re.compile(r'[A-Za-z0-9_+(). @-]+')
RESERVED = re.compile(r'CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]')
VERSION = re.compile(r'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)')


def path_index(paths):
    if not isinstance(paths, list):
        raise ValueError('The payload paths must be a list.')
    indexed = {}
    for path in paths:
        if not isinstance(path, str) or not path:
            raise ValueError('The payload paths must be non-empty strings.')
        for part in path.split('\\'):
            stem = part.split('.', 1)[0].rstrip().upper()
            if (not COMPONENT.fullmatch(part) or part.startswith(' ') or part.endswith(('.', ' '))
                    or RESERVED.fullmatch(stem) or re.fullmatch(r'UNINS[0-9]{3}', stem)):
                raise ValueError(f'Unsafe Windows payload path: {path!r}.')
        if path.lower() in indexed:
            raise ValueError(f'Duplicate Windows payload path: {path!r}.')
        indexed[path.lower()] = path
    return indexed


def payload_paths(directory):
    paths = []
    for path in directory.rglob('*'):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f'Links are not supported in the Windows payload: {path}.')
        if path.is_file():
            paths.append('\\'.join(path.relative_to(directory).parts))
    if not paths:
        raise ValueError(f'The Windows installer payload is empty: {directory}.')
    return sorted(paths, key=str.lower)


def render_plan(version, paths, reviewed):
    current = path_index(paths)
    if not isinstance(reviewed, dict) or set(reviewed) != {'previous_version', 'previous_paths', 'remove'}:
        raise ValueError('The Windows upgrade plan must specify previous_version, previous_paths and remove.')
    previous_version = reviewed['previous_version']
    previous = path_index(reviewed['previous_paths'])
    expected = path_index(reviewed['remove'])
    if not VERSION.fullmatch(version):
        raise ValueError(f'Unsupported Windows pilot version: {version!r}.')
    if previous_version is None:
        if previous or expected:
            raise ValueError('A clean-reinstall plan cannot remove prior files.')
    elif (not isinstance(previous_version, str) or not VERSION.fullmatch(previous_version)
          or tuple(map(int, previous_version.split('.'))) <= (0, 3, 0)
          or tuple(map(int, previous_version.split('.'))) >= tuple(map(int, version.split('.')))
          or not previous):
        raise ValueError('Specify a prior managed release newer than 0.3.0 and its payload paths.')
    removed = {key: previous[key] for key in sorted(previous.keys() - current.keys())}
    if removed != expected:
        missing = [name for key, name in removed.items() if expected.get(key) != name]
        extra = [name for key, name in expected.items() if removed.get(key) != name]
        raise ValueError(f'The reviewed deletion list differs from the payload. Missing: {missing}. Extra: {extra}.')

    plan = [f'#define PriorManagedVersion "{previous_version or ""}"', '', '[InstallDelete]']
    plan += [f'Type: files; Name: "{{app}}\\{name}"; Check: RemoveOwnedFile(\'{name}\'); '
             f'AfterInstall: VerifyOwnedFileRemoved(\'{name}\')'
             for name in removed.values()]
    checks = ['procedure CheckRemovalPaths;', 'begin']
    checks += [f"  CheckOwnedFile('{name}');" for name in removed.values()]
    checks += ['end;']
    return '\n'.join(plan) + '\n', '\n'.join(checks) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('payload', type=Path)
    parser.add_argument('version')
    parser.add_argument('include', type=Path)
    parser.add_argument('checks', type=Path)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('--reviewed', type=Path)
    args = parser.parse_args()
    try:
        if args.reviewed is None and args.version != LEGACY_VERSION:
            raise ValueError(f'A reviewed installer upgrade plan is required for {args.version}.')
        reviewed = (json.loads(args.reviewed.read_text(encoding='utf-8-sig')) if args.reviewed else
                    {'previous_version': None, 'previous_paths': [], 'remove': []})
        paths = payload_paths(args.payload)
        plan, checks = render_plan(args.version, paths, reviewed)
        args.include.write_text(plan, encoding='ascii')
        args.checks.write_text(checks, encoding='ascii')
        args.inventory.write_text(json.dumps({'version': args.version, 'paths': paths}, indent=2) + '\n', encoding='ascii')
    except (ValueError, OSError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
