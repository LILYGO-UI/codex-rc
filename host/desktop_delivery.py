"""Hand a durable board-created thread to the local desktop once."""
import asyncio
from contextlib import closing
import hashlib
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import time
from uuid import UUID

from lan_common import existing_or_current, rc_env

log = logging.getLogger(__name__)


def short_title(text):
    return ' '.join(text.split())[:72].strip()


async def open_thread(thread_id):
    tid = str(UUID(thread_id))
    uri = f'codex://threads/{tid}'
    if sys.platform == 'darwin':
        process = await asyncio.create_subprocess_exec(
            '/usr/bin/open', '-g', '-b', 'com.openai.codex',
            '--env', 'CODEX_APP_SERVER_USE_LOCAL_DAEMON=1', uri,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL)
    elif os.name == 'nt':
        os.startfile(uri)
        return
    else:
        opener = shutil.which('xdg-open') or shutil.which('gio')
        if opener is None:
            raise OSError('No desktop application was found to open Codex links.')
        args = (opener, 'open', uri) if Path(opener).name == 'gio' else (opener, uri)
        process = await asyncio.create_subprocess_exec(
            *args, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        result = await asyncio.wait_for(process.wait(), 8)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise
    if result:
        raise OSError(f'Could not open the Codex session link (exit code {result}).')


class DesktopDelivery:
    def __init__(self, path, opener=open_thread, clock=time.time):
        self.path, self.opener, self.clock = path, opener, clock
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.touch(mode=0o600, exist_ok=True)
        with closing(self.connect()) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS pending (
                thread_id TEXT PRIMARY KEY, queued REAL NOT NULL, due REAL NOT NULL, lease REAL DEFAULT 0, title TEXT)''')

    def connect(self):
        return sqlite3.connect(self.path, isolation_level=None, timeout=1)

    def created(self, thread_id):
        tid = str(UUID(thread_id))
        now = self.clock()
        with closing(self.connect()) as db:
            db.execute('INSERT OR IGNORE INTO pending(thread_id,queued,due) VALUES (?,?,?)', (tid, now, now+2))

    def accepted(self, thread_id, text):
        # Only rows previously created by the board can trigger a desktop open.
        with closing(self.connect()) as db:
            db.execute('UPDATE pending SET title=?, due=? WHERE thread_id=? AND title IS NULL',
                       (short_title(text), self.clock(), thread_id))

    def due(self):
        now = self.clock()
        with closing(self.connect()) as db:
            db.execute('DELETE FROM pending WHERE queued<?', (now-7*86400,))
            rows = db.execute('SELECT thread_id FROM pending WHERE due<=? AND lease<=? ORDER BY due LIMIT 8',
                              (now, now))
            return rows.fetchall()

    def claim(self, tid):
        now = self.clock()
        with closing(self.connect()) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT title FROM pending WHERE thread_id=? AND due<=? AND lease<=?',
                             (tid, now, now)).fetchone()
            if row is not None:
                db.execute('UPDATE pending SET lease=? WHERE thread_id=?', (now+90, tid))
            db.commit()
        return row

    async def deliver(self, rpc, tid):
        row = self.claim(tid)
        if row is None:
            return
        retry = 10
        try:
            thread = (await rpc.call('thread/read', threadId=tid, includeTurns=False))['thread']
            if thread.get('id') != tid or not thread.get('path'):
                return
            if Path(thread['path']).parent.name == 'archived_sessions':
                with closing(self.connect()) as db:
                    db.execute('DELETE FROM pending WHERE thread_id=?', (tid,))
                return
            # A newly started thread may be in memory without a stored first turn.
            page = await rpc.call('thread/turns/list', threadId=tid, limit=1,
                                  sortDirection='asc', itemsView='notLoaded')
            if not page['data']:
                return
            label = row[0] or short_title(thread.get('preview') or '')
            if label and not (thread.get('name') or '').strip():
                await rpc.call('thread/name/set', threadId=tid, name=label)
            await self.opener(tid)
            with closing(self.connect()) as db:
                db.execute('DELETE FROM pending WHERE thread_id=?', (tid,))
            return
        except (OSError, RuntimeError, asyncio.TimeoutError) as exc:
            retry = 30
            log.warning('Desktop delivery pending for %s (%s)', tid, type(exc).__name__)
        finally:
            with closing(self.connect()) as db:
                db.execute('UPDATE pending SET lease=0, due=? WHERE thread_id=?', (self.clock()+retry, tid))


def for_profile(profile):
    state_dir = rc_env('STATE_DIR')
    if state_dir:
        root = legacy_root = Path(state_dir)
    elif os.name == 'nt':
        base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'LilyGo'
        root, legacy_root = base / 'CodexRC' / 'state', base / 'AgentRC' / 'state'
    else:
        root = legacy_root = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local' / 'state')
    key = hashlib.sha256(os.fsencode(Path(profile).resolve())).hexdigest()[:16]
    try:
        return DesktopDelivery(existing_or_current(root / 'lilygo-codex-rc' / key / 'desktop.sqlite',
                                                   legacy_root / 'lilygo-agent-rc' / key / 'desktop.sqlite'))
    except (OSError, sqlite3.Error) as exc:
        log.warning('Desktop delivery storage unavailable (%s)', type(exc).__name__)
        return None

