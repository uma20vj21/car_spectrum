"""Preserve source files before consolidating the historical project layout."""

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

PROJECT = Path(__file__).resolve().parents[2]
REPOSITORY = PROJECT.parent
SKIP = {
    '.git', '.dart_tool', '.gradle', '.idea', '.widget_preview',
    '.plugin_symlinks', '__pycache__', 'build', 'ephemeral',
}


def sources(path):
    if path.is_symlink():
        return
    if path.is_file():
        yield path
    elif path.is_dir():
        for child in sorted(path.iterdir()):
            if child.name not in SKIP:
                yield from sources(child)


def main():
    backup = PROJECT / 'backups/layout_before_20261014.zip'
    if backup.exists():
        raise SystemExit('Existing layout backup will not be overwritten.')
    old = [REPOSITORY / name for name in (
        'android', 'ios', 'lib', 'linux', 'macos', 'test', 'web', 'windows',
        'car_spectrum', 'docs', '.metadata', 'analysis_options.yaml',
        'local.properties', 'pubspec.yaml', 'pubspec.lock', 'README.md', '.gitignore',
    )]
    current = [PROJECT / name for name in (
        'src', 'native', 'tests', 'tools', 'scripts', 'docs', 'pyproject.toml',
        'requirements.txt', 'run_windows.vbs', 'run_windows.bat',
        'run_tests_windows.bat', 'README.md',
    )]
    manifest = []
    with ZipFile(backup, 'w', ZIP_DEFLATED) as archive:
        for root in old + current:
            for source in sources(root):
                name = source.relative_to(REPOSITORY).as_posix()
                archive.write(source, name)
                manifest.append({'path': name, 'size': source.stat().st_size,
                                 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()})
    with ZipFile(backup) as archive:
        invalid = archive.testzip()
        if invalid:
            raise RuntimeError(f'Invalid backup entry: {invalid}')
    report = PROJECT / 'reports/organization/source_archive.json'
    report.write_text(json.dumps({'archive': str(backup), 'file_count': len(manifest),
                                 'files': manifest}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Verified source backup: {backup} ({len(manifest)} files)')


if __name__ == '__main__':
    main()
