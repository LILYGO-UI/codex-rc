#!/usr/bin/env python3
"""Install Codex RC host helpers and their Python dependencies."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys


PYTHON_FILES = (
    'codex_rc.py',
    'bridge.py',
    'desktop_delivery.py',
    'lan_common.py',
    'lan_device.py',
    'lan_discovery.py',
    'lan_server.py',
)


def install_root() -> Path:
    if os.name == 'nt':
        base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
        return base / 'LilyGo' / 'CodexRC'
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'lilygo-codex-rc'


def executable(root: Path) -> Path:
    return root / 'venv' / ('Scripts' if os.name == 'nt' else 'bin') / ('python.exe' if os.name == 'nt' else 'python')


def write_unix_launcher(path: Path, python: Path, script: Path) -> None:
    path.write_text(
        '#!/bin/sh\n'
        'set -eu\n'
        f'exec {shlex.quote(str(python))} -I -B {shlex.quote(str(script))} "$@"\n',
        encoding='utf-8',
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_windows_launcher(path: Path, python: Path, script: Path) -> None:
    with path.open('w', encoding='utf-8', newline='') as handle:
        handle.write(
            '@echo off\r\n'
            f'"{python}" -I -B "{script}" %*\r\n'
        )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--legacy-launchers', action='store_true',
                        help='also install the separate pair and bridge commands for older clients')
    args = parser.parse_args(argv)
    source = Path(__file__).resolve().parent
    root = install_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    venv_dir = root / 'venv'
    python = executable(root)

    if not python.exists():
        subprocess.check_call([sys.executable, '-m', 'venv', str(venv_dir)])
        python = executable(root)

    subprocess.check_call([
        str(python), '-m', 'pip', 'install', '--disable-pip-version-check',
        '-r', str(source / 'pair-requirements.txt'),
    ])

    for name in PYTHON_FILES:
        shutil.copy2(source / name, root / name)

    if os.name == 'nt':
        bin_dir = root / 'bin'
        legacy_bin = root.parent / 'AgentRC' / 'bin'
        write_launcher, suffix = write_windows_launcher, '.cmd'
    else:
        bin_dir = legacy_bin = Path.home() / '.local' / 'bin'
        write_launcher, suffix = write_unix_launcher, ''
    bin_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    launcher = bin_dir / f'codex-rc{suffix}'
    write_launcher(launcher, python, root / 'codex_rc.py')
    # Prior installs already have working launchers pointing at these Python files.
    if args.legacy_launchers:
        legacy_bin.mkdir(mode=0o700, parents=True, exist_ok=True)
        for command, script in (('bridge', 'bridge.py'), ('pair', 'lan_server.py')):
            write_launcher(bin_dir / f'codex-rc-{command}{suffix}', python, root / script)
            write_launcher(legacy_bin / f'agent-rc-{command}{suffix}', python, root / script)
    print(f'Installed Codex RC in {root}')
    display = subprocess.list2cmdline([str(launcher)]) if os.name == 'nt' else shlex.quote(str(launcher))
    print(f'Get a pairing code: {display} pair')
    print(f'Command help: {display} --help')

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
