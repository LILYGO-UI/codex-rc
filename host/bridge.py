#!/usr/bin/env python3
"""Codex RC's SSH command. One stdio client shares the desktop's Codex socket."""
import argparse
import asyncio
import contextlib
import inspect
import json
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import desktop_delivery
from lan_common import rc_env


class RemoteError(RuntimeError):
    pass


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def connect_app_server(path, **options):
    from websockets.asyncio.client import connect, unix_connect

    endpoint = rc_env('APP_SERVER_URL')
    if endpoint and endpoint.startswith(('ws://', 'wss://')):
        if 'proxy' in inspect.signature(connect).parameters:
            options.setdefault('proxy', None)
        return connect(endpoint, **options)
    if endpoint and endpoint.startswith('unix://'):
        path = endpoint[7:]
    return unix_connect(str(path), uri='ws://localhost/rpc', **options)


class Rpc:
    def __init__(self, websocket):
        self.ws = websocket
        self.sequence = 0
        self.waiting = {}

    async def call(self, method, **params):
        self.sequence += 1
        key = self.sequence
        future = asyncio.get_running_loop().create_future()
        self.waiting[key] = future
        try:
            await self.ws.send(encode(dict(id=key, method=method, params=params)))
            return await asyncio.wait_for(future, 20)
        except asyncio.TimeoutError as exc:
            raise RemoteError(f'{method} timed out. Refresh to check the status.') from exc
        finally:
            self.waiting.pop(key, None)

    async def read(self, event):
        try:
            async for frame in self.ws:
                msg = json.loads(frame)
                if 'method' in msg:
                    event(msg)
                elif msg.get('id') in self.waiting:
                    future = self.waiting[msg['id']]
                    if not future.done():
                        if 'error' in msg:
                            future.set_exception(RemoteError(msg['error']['message']))
                        else:
                            future.set_result(msg['result'])
        finally:
            for future in self.waiting.values():
                if not future.done():
                    future.set_exception(RemoteError('The desktop connection closed.'))


PAGE = 30
# Older board apps use these wire values to flag waiting tasks and label the scope of a grant.
WAITING_APPROVAL = '等待审批'
WAITING_INPUT = '等待输入'
TURN_PERMISSIONS = '本轮权限'
SUPPORTED = {'item/commandExecution/requestApproval': 'Run command',
             'item/fileChange/requestApproval': 'Change files',
             'item/permissions/requestApproval': TURN_PERMISSIONS}


def status(value):
    flags = value.get('activeFlags', [])
    if 'waitingOnApproval' in flags:
        return WAITING_APPROVAL
    if 'waitingOnUserInput' in flags:
        return WAITING_INPUT
    return {'active': 'Running', 'idle': 'Idle', 'notLoaded': 'Past task',
            'systemError': 'Error'}.get(value.get('type'), 'Unknown')


def title(thread):
    return (thread.get('name') or thread.get('preview') or 'Untitled task')[:180]


def item_text(item):
    kind = item.get('type')
    if kind == 'agentMessage':
        return 'Codex', item.get('text', '')
    if kind == 'userMessage':
        return 'You', '\n'.join(x.get('text', '') for x in item['content'] if x['type'] == 'text')
    if kind == 'commandExecution':
        return 'Command', (item.get('command') or '') + '\n' + (item.get('aggregatedOutput') or '')
    if kind == 'fileChange':
        return 'Files', '\n'.join(c['path'] for c in item.get('changes', []))
    return '', ''


class DesktopIndex:
    """Read only desktop membership hints for threads predating projectId."""
    def __init__(self, profile):
        self.profile = Path(profile)
        self.stamp = None
        self.tree = {}

    def memberships(self, projects):
        path = self.profile / '.codex-global-state.json'
        try:
            info = path.stat()
            stamp = (info.st_ino, info.st_mtime_ns, info.st_size)
            if stamp != self.stamp:
                tree = json.loads(path.read_bytes())
                if not isinstance(tree, dict):
                    return {}
                self.tree = {k: tree.get(k, {}) for k in ('thread-project-assignments',
                             'thread-project-membership-host-ids', 'app-server-project-id-by-legacy-project-id-by-host')}
                self.tree['projectless'] = set(tree.get('projectless-thread-ids', []))
                self.stamp = stamp
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError):
            pass  # Keep the previous complete index during a desktop write.
        known = {p['id'] for p in projects}
        key = 'local:' + str(self.profile.resolve())
        maps = self.tree.get('app-server-project-id-by-legacy-project-id-by-host', {})
        aliases = maps.get(key, {}) if isinstance(maps, dict) else {}
        assignments = self.tree.get('thread-project-assignments', {})
        hosts = self.tree.get('thread-project-membership-host-ids', {})
        if not all(isinstance(obj, dict) for obj in (aliases, assignments, hosts)):
            return {}
        result = {}
        for tid, membership in assignments.items():
            if not isinstance(membership, dict) or membership.get('projectKind') != 'local':
                continue
            if tid in self.tree.get('projectless', ()) or hosts.get(tid) not in (None, 'local', key):
                continue
            legacy = membership.get('projectId')
            native = aliases.get(legacy, legacy)
            if native in known:
                result[tid] = native
        return result


def task_metadata(thread):
    return dict(id=thread['id'], title=title(thread), status=status(thread['status']), updated=thread.get('updatedAt', 0))


class Controller:
    def __init__(self, rpc, emit, desktop_index=None, delivery=None):
        self.rpc, self.emit = rpc, emit
        self.desktop_index = desktop_index
        self.delivery = delivery
        self.unassigned_cache = []
        self.cache_until = 0
        self.projects, self.tasks, self.waiting = [], [], []
        self.browsing = False
        self.project = None
        self.pages = 1
        self.more = False
        self.thread = ''
        self.name = self.turn = ''
        self.subscribed = False
        self.writable = False
        self.thread_status = 'Unknown'
        self.items, self.approvals = {}, {}
        self.file_items = {}
        self.opening = None
        self.turn_revision = 0
        self.catalog_dirty = True
        self.changed = True
        self.lock = asyncio.Lock()

    def snapshot(self):
        return dict(type='state', projects=[dict(id=p['id'], name=p['name']) for p in self.projects],
                    browsing=self.browsing, project=self.project, tasks=self.tasks, waiting=self.waiting, more=self.more,
                    thread=self.thread, title=self.name, status=self.thread_status, turn=self.turn,
                    writable=self.writable, messages=list(self.items.values()),
                    approvals=[{k: v for k, v in a.items() if k in ('token', 'title', 'detail', 'allow', 'deny', 'denial')}
                               for a in self.approvals.values() if a['thread'] == self.thread])

    async def waiting_tasks(self):
        # Only loaded threads can be waiting. Read metadata without resuming
        # any thread until the user actually selects it.
        async def metadata(tid):
            try:
                thread = (await self.rpc.call('thread/read', threadId=tid, includeTurns=False))['thread']
            except RemoteError:  # May close between list and read.
                return None
            state = status(thread['status'])
            if state in (WAITING_APPROVAL, WAITING_INPUT):
                return dict(id=tid, title=title(thread), status=state)
            return None

        result = []
        cursor = None
        while True:
            page = await self.rpc.call('thread/loaded/list', limit=48, cursor=cursor)
            ids = page['data']
            for i in range(0, len(ids), 6):
                entries = await asyncio.gather(*(metadata(tid) for tid in ids[i:i+6]))
                result.extend(entry for entry in entries if entry is not None)
            cursor = page.get('nextCursor')
            if not cursor:
                return result

    async def unassigned(self):
        now = asyncio.get_running_loop().time()
        if now < self.cache_until:
            return self.unassigned_cache
        rows = []
        cursor = None
        while True:
            page = await self.rpc.call('thread/list', projectId=None, modelProviders=[], archived=False,
                                       sortKey='updated_at', sortDirection='desc', useStateDbOnly=True,
                                       cursor=cursor, limit=100)
            rows.extend(task_metadata(t) for t in page['data'] if not t.get('projectId'))
            cursor = page.get('nextCursor')
            if not cursor:
                break
        self.unassigned_cache, self.cache_until = rows, now + 25
        return rows

    async def project_tasks(self, projects):
        membership = self.desktop_index.memberships(projects) if self.desktop_index else {}
        compatible = bool(membership) and (self.project is None or self.project in membership.values())
        tasks = {}
        cursor = None
        if self.project is not None or not compatible:
            for _ in range(self.pages):
                page = await self.rpc.call('thread/list', projectId=self.project, cursor=cursor, limit=PAGE,
                                           archived=False, modelProviders=[], sortKey='updated_at', sortDirection='desc')
                tasks.update((t['id'], task_metadata(t)) for t in page['data'])
                cursor = page.get('nextCursor')
                if not cursor:
                    break
        if compatible:
            for t in await self.unassigned():
                if membership.get(t['id']) == self.project:
                    tasks.setdefault(t['id'], t)
        ordered = sorted(tasks.values(), key=lambda t: -t['updated'])
        count = self.pages * PAGE
        return ordered[:count], bool(cursor) or len(ordered) > count

    async def catalog(self):
        projects = []
        cursor = None
        while True:
            result = await self.rpc.call('project/list', limit=100, cursor=cursor, sortKey='position', sortDirection='asc')
            projects.extend(result['data'])
            cursor = result.get('nextCursor')
            if not cursor:
                break
        tasks = []
        more = False
        if self.browsing and (self.project is None or any(p['id'] == self.project for p in projects)):
            tasks, more = await self.project_tasks(projects)
        elif self.browsing:
            await self.leave()
            self.browsing = False
            self.project = None
        waiting = await self.waiting_tasks() if not self.browsing and not self.thread else self.waiting
        tasks.sort(key=lambda t: t['status'] not in (WAITING_APPROVAL, WAITING_INPUT))
        if (self.projects, self.tasks, self.more, self.waiting) != (projects, tasks, more, waiting):
            self.projects, self.tasks, self.more, self.waiting = projects, tasks, more, waiting
            self.changed = True

    def put(self, key, role, text):
        if not role:
            return
        self.items[key] = dict(role=role, text=text[-1800:])
        while len(self.items) > 16:
            del self.items[next(iter(self.items))]
        self.changed = True

    def item(self, item):
        if item.get('type') == 'fileChange':
            self.file_items[item['id']] = [c['path'] for c in item.get('changes', [])]
            while len(self.file_items) > 32:
                del self.file_items[next(iter(self.file_items))]
        self.put(item['id'], *item_text(item))

    def request(self, key, method, p):
        if p.get('threadId') != self.thread or not self.thread:
            return
        # Only a live server request grants the ability to answer. History and
        # waitingOnApproval flags never create approval buttons.
        allow = deny = False
        denial = 'decline'
        if method in SUPPORTED:
            choices = p.get('availableDecisions')
            allow = choices is None or 'accept' in choices
            deny = choices is None or 'decline' in choices or 'cancel' in choices
            if choices is not None and 'decline' not in choices and 'cancel' in choices:
                denial = 'cancel'
        fields = [('command', 'Command'), ('cwd', 'Working directory'), ('reason', 'Reason'),
                  ('environmentId', 'Environment'), ('additionalPermissions', 'Additional permissions'),
                  ('permissions', 'Turn permissions'), ('networkApprovalContext', 'Network request'), ('grantRoot', 'Write access')]
        details = {}
        if method in SUPPORTED:
            details = {label: p[k] for k, label in fields if p.get(k) is not None}
            if not p.get('command') and p.get('commandActions'):
                details['Actions'] = p['commandActions']
        if method == 'item/fileChange/requestApproval':
            paths = self.file_items.get(p['itemId'], [])
            if paths:
                details['Files'] = paths
            # grantRoot can authorize writes for the remainder of the session.
            allow = allow and bool(paths) and not p.get('grantRoot')
        if method == 'item/commandExecution/requestApproval':
            allow = allow and bool(p.get('command') or p.get('commandActions') or p.get('networkApprovalContext'))
        if method == 'item/permissions/requestApproval':
            allow = bool(p.get('permissions'))
        text = '\n\n'.join(f'{label}  {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}'
                             for label, value in details.items()) or 'View the request details on your computer.'
        if len(text) > 3000:
            text = text[:3000] + '\n… View the full request on your computer.'
            allow = False
        self.approvals[key] = dict(token=secrets.token_hex(12), title=SUPPORTED.get(method, 'Review on your computer'),
                                   detail=text, allow=allow, deny=deny, denial=denial, method=method, params=p,
                                   thread=self.thread, turn=p.get('turnId'))
        self.changed = True

    def event(self, msg):
        p, method = msg.get('params') or {}, msg['method']
        if method in ('project/changed', 'thread/project/updated', 'thread/started', 'thread/name/updated',
                      'thread/archived', 'thread/deleted', 'thread/unarchived', 'thread/status/changed'):
            self.catalog_dirty = True
        if method in ('thread/started', 'thread/archived', 'thread/deleted', 'thread/unarchived',
                      'thread/name/updated', 'thread/project/updated'):
            self.cache_until = 0
        elif method == 'thread/status/changed':
            for cached in self.unassigned_cache:
                if cached['id'] == p['threadId']:
                    cached['status'] = status(p['status'])
                    self.changed = True
                    break
        if self.opening is not None and p.get('threadId') == self.thread:
            self.opening.append(msg)
            return
        if p.get('threadId') != self.thread or not self.thread:
            return
        if not self.subscribed and method not in ('thread/name/updated', 'thread/archived', 'thread/deleted'):
            return  # A history snapshot has no live turn or approval requests.
        if 'id' in msg:
            self.request(msg['id'], method, p)
        elif method == 'serverRequest/resolved':
            self.approvals.pop(p['requestId'], None)
        elif method == 'thread/status/changed':
            self.thread_status = status(p['status'])
        elif method == 'thread/name/updated':
            self.name = p.get('threadName') or self.name
        elif method == 'turn/started':
            self.turn_revision += 1
            self.turn = p['turn']['id']
            self.thread_status = 'Running'
        elif method == 'turn/completed':
            self.turn_revision += 1
            ended = p['turn']['id']
            if self.turn == ended:
                self.turn = ''
                self.thread_status = 'Idle'
            self.approvals = {k: a for k, a in self.approvals.items() if a['turn'] != ended}
            error = p['turn'].get('error')
            if error:
                self.put('error-' + ended, 'Error', error['message'])
        elif method in ('item/started', 'item/completed'):
            self.item(p['item'])
        elif method in ('item/agentMessage/delta', 'item/commandExecution/outputDelta'):
            key = p['itemId']
            role = 'Codex' if method == 'item/agentMessage/delta' else 'Command'
            self.put(key, role, self.items.get(key, {}).get('text', '') + p['delta'])
        elif method in ('thread/archived', 'thread/deleted', 'thread/closed'):
            self.reset_thread()
        else:
            return
        self.changed = True

    def reset_thread(self):
        self.thread = self.name = self.turn = ''
        self.subscribed = False
        self.writable = False
        self.thread_status = 'Unknown'
        self.items.clear()
        self.file_items.clear()
        self.approvals.clear()
        self.changed = True

    async def leave(self):
        previous = self.thread if self.subscribed else None
        self.reset_thread()
        if previous:
            await self.rpc.call('thread/unsubscribe', threadId=previous)

    async def open_thread(self, tid):
        if tid == self.thread:
            return
        await self.leave()
        self.thread = tid
        try:
            await self.load_thread(tid)
        except (Exception, asyncio.CancelledError):
            self.reset_thread()
            raise

    def set_thread_metadata(self, thread):
        self.name = title(thread)
        self.thread_status = status(thread['status'])
        # An unloaded thread reports null. Check the live capability on send.
        self.writable = thread.get('canAcceptDirectInput') is not False

    async def load_thread(self, tid, *, for_input=False):
        """Read stored history, joining a live thread for events or explicit input."""
        self.opening = []
        live = None
        try:
            join = for_input
            if not for_input:
                thread = (await self.rpc.call('thread/read', threadId=tid, includeTurns=False))['thread']
                self.set_thread_metadata(thread)
                join = thread['status']['type'] != 'notLoaded'
            if join:
                try:
                    live = (await self.rpc.call('thread/resume', threadId=tid, excludeTurns=True))['thread']
                    self.subscribed = True
                except RemoteError as exc:
                    if f'thread {tid} already has an active writer' not in str(exc):
                        raise
                    self.thread_status = 'Read-only: another Codex session is using this task.'
                    self.writable = False
                    self.changed = True
                    if for_input:
                        raise RemoteError('Instruction not sent. Continue in the session using this task or reopen the task later.') from exc
            # A page, not a full transcript, bounds a device's initial load.
            page = await self.rpc.call('thread/turns/list', threadId=tid, limit=4, itemsView='full', sortDirection='desc')
            if live is not None:
                self.set_thread_metadata(live)
            self.turn = ''
            self.items.clear()
            self.file_items.clear()
            for turn in reversed(page['data']):
                if self.subscribed and turn['status'] == 'inProgress':
                    self.turn = turn['id']
                for item in turn['items']:
                    self.item(item)
        except (Exception, asyncio.CancelledError):
            if self.subscribed:
                self.subscribed = False
                self.turn = ''
                with contextlib.suppress(RemoteError):
                    await self.rpc.call('thread/unsubscribe', threadId=tid)
            raise
        finally:
            buffered, self.opening = self.opening, None
            # Snapshot items already include pre-response stream tokens. Keep
            # completed items and new deltas, avoid duplicating snapshot text.
            snapshot_ids = set(self.items)
            for msg in buffered:
                if msg['method'] in ('item/agentMessage/delta', 'item/commandExecution/outputDelta') and msg['params']['itemId'] in snapshot_ids:
                    continue
                self.event(msg)
            self.changed = True

    async def command(self, c):
        op = c.get('op')
        if op == 'projects':
            await self.leave()
            self.browsing, self.project = False, None
        elif op == 'project':
            project = c['project']
            if project is not None and not any(p['id'] == project for p in self.projects):
                raise RemoteError('The project changed. Refresh the project list.')
            await self.leave()
            self.project, self.browsing, self.pages = project, True, 1
        elif op == 'tasks':
            await self.leave()
        elif op == 'more' and self.more:
            self.pages += 1
        elif op == 'open':
            if not any(t['id'] == c['thread'] for t in (self.tasks if self.browsing else self.waiting)):
                raise RemoteError('The task changed. Refresh the task list.')
            await self.open_thread(c['thread'])
            return
        elif op == 'new':
            project = next((p for p in self.projects if p['id'] == c['project'] == self.project), None)
            if not self.browsing or not project or not project.get('roots'):
                raise RemoteError('Choose a project with a working directory to create a task.')
            await self.leave()
            # thread/start already subscribes this client. Until the first turn
            # is saved there may be no rollout for thread/resume to hydrate.
            result = await self.rpc.call('thread/start', projectId=project['id'], cwd=project['roots'][0]['path'],
                                         threadSource='user', ephemeral=False)
            thread = result['thread']
            self.thread = thread['id']
            self.subscribed = True
            if self.delivery is not None:
                self.record_delivery(self.delivery.created, self.thread)
            self.set_thread_metadata(thread)
        elif op in ('send', 'stop', 'decide'):
            if not self.thread or c.get('thread') != self.thread:
                raise RemoteError('The selected task changed. Check it and try again.')
            if op == 'decide':
                await self.decide(c)
                return
            if c.get('turn') != self.turn:
                raise RemoteError('The turn changed. Check the task and try again.')
            if op == 'stop' and self.subscribed and self.turn:
                await self.rpc.call('turn/interrupt', threadId=self.thread, turnId=self.turn)
            elif op == 'send' and self.writable:
                text = c.get('text', '').strip()
                if not text or len(text) > 4096:
                    raise RemoteError('Enter between 1 and 4096 characters.')
                if not self.subscribed:
                    await self.load_thread(c['thread'], for_input=True)
                    if self.thread != c['thread'] or self.turn != c.get('turn'):
                        raise RemoteError('The turn changed. Check the task and try again.')
                    if not self.writable:
                        raise RemoteError('This action is unavailable for this task.')
                params = dict(threadId=self.thread, input=[dict(type='text', text=text)])
                if self.turn:
                    await self.rpc.call('turn/steer', expectedTurnId=self.turn, **params)
                else:
                    revision = self.turn_revision
                    result = await self.rpc.call('turn/start', **params)
                    if self.delivery is not None:
                        self.record_delivery(self.delivery.accepted, params['threadId'], text)
                    if revision == self.turn_revision and self.thread == params['threadId'] and result['turn']['status'] == 'inProgress':
                        self.turn = result['turn']['id']
                self.changed = True
            else:
                raise RemoteError('This action is unavailable for this task.')
            return
        elif op != 'refresh':
            raise RemoteError('Invalid action.')
        self.changed = True
        await self.catalog()

    @staticmethod
    def record_delivery(record, *args):
        try:
            record(*args)
        except (sqlite3.Error, OSError, ValueError):
            # The Codex operation already succeeded; a delivery error must never
            # turn that acknowledgement into a failure and duplicate the turn.
            logging.exception('Unable to record desktop delivery')

    async def decide(self, c):
        pair = next(((k, a) for k, a in self.approvals.items() if a['token'] == c.get('token')), None)
        if not pair:
            raise RemoteError('This approval request expired or was resolved on your computer.')
        key, a = pair
        choice = c.get('choice')
        if choice not in ('allow', 'deny') or not a[choice]:
            raise RemoteError('This approval option is unavailable.')
        if a['method'] == 'item/permissions/requestApproval':
            result = dict(permissions=a['params']['permissions'] if choice == 'allow' else {}, scope='turn')
        else:
            result = dict(decision='accept' if choice == 'allow' else a['denial'])
        del self.approvals[key]
        self.changed = True
        await self.rpc.ws.send(encode(dict(id=key, result=result)))

    async def poll(self):
        last = 0.0
        loop = asyncio.get_running_loop()
        while True:
            now = loop.time()
            if self.catalog_dirty or now - last >= 6:
                self.catalog_dirty = False
                async with self.lock:
                    await self.catalog()
                last = loop.time()
            if self.changed and not self.lock.locked():
                self.changed = False
                self.emit(self.snapshot())
            await asyncio.sleep(.12)


async def session(ws, stdin, emit, desktop_index=None, delivery=None):
    rpc = Rpc(ws)
    ctrl = Controller(rpc, emit, desktop_index, delivery)

    async def ui():
        await rpc.call('initialize', clientInfo=dict(name='lilygo_codex_rc', version='0.1.0'),
                       capabilities=dict(experimentalApi=True))
        await ws.send(encode(dict(method='initialized')))
        async with ctrl.lock:
            await ctrl.catalog()
        emit(ctrl.snapshot())
        ticker = asyncio.create_task(ctrl.poll())

        async def commands():
            while True:
                raw = await stdin.readline()
                if not raw:
                    return
                seq = None
                try:
                    cmd = json.loads(raw)
                    seq = cmd['seq']
                    async with ctrl.lock:
                        await ctrl.command(cmd)
                        emit(ctrl.snapshot())
                    emit(dict(type='ack', seq=seq))
                except (RemoteError, ValueError, KeyError, TypeError) as exc:
                    emit(dict(type='error', seq=seq, message=str(exc)))

        await until_first(ticker, asyncio.create_task(commands()))

    await until_first(asyncio.create_task(rpc.read(ctrl.event)), asyncio.create_task(ui()))


async def deliver_to_desktop(socket, delivery):
    from websockets.exceptions import WebSocketException
    while True:
        try:
            pending = delivery.due()
            if pending:
                async with connect_app_server(socket, open_timeout=6) as ws:
                    rpc = Rpc(ws)
                    reader = asyncio.create_task(rpc.read(lambda msg: None))
                    try:
                        await rpc.call('initialize', clientInfo=dict(name='lilygo_codex_rc_desktop', version='0.2.1'),
                                       capabilities=dict(experimentalApi=True))
                        await ws.send(encode(dict(method='initialized')))
                        for (tid,) in pending:
                            await delivery.deliver(rpc, tid)
                    finally:
                        reader.cancel()
                        await asyncio.gather(reader, return_exceptions=True)
        except (OSError, RemoteError, sqlite3.Error, WebSocketException) as exc:
            logging.warning('Desktop delivery will retry (%s)', type(exc).__name__)
        await asyncio.sleep(2)


async def until_first(*tasks):
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def emit(value):
    print(encode(value), flush=True)


async def run(path, check=False):
    from websockets.exceptions import WebSocketException
    try:
        async with connect_app_server(path, open_timeout=6, max_size=32 * 1024 * 1024) as ws:
            if check:
                rpc = Rpc(ws)
                reader = asyncio.create_task(rpc.read(lambda msg: None))
                try:
                    await rpc.call('initialize', clientInfo=dict(name='lilygo_codex_rc_check', version='0.1.0'),
                                   capabilities=dict(experimentalApi=True))
                    await ws.send(encode(dict(method='initialized')))
                    await rpc.call('project/list', limit=1)
                    print('Connected to the shared Codex App Server. The project API is available.')
                finally:
                    reader.cancel()
                    await asyncio.gather(reader, return_exceptions=True)
                return
            stdin = asyncio.StreamReader(limit=65536)
            await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(stdin), sys.stdin.buffer)
            profile = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex'))
            delivery = desktop_delivery.for_profile(profile)
            board = session(ws, stdin, emit, DesktopIndex(profile), delivery)
            if delivery is None:
                await board
            else:
                await until_first(asyncio.create_task(board), asyncio.create_task(deliver_to_desktop(path, delivery)))
    except WebSocketException as exc:
        raise RemoteError(f'WebSocket connection failed: {exc}') from exc


def main(argv=None):
    default = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')) / 'app-server-control/app-server-control.sock'
    parser = argparse.ArgumentParser(prog='codex-rc bridge', description=__doc__)
    parser.add_argument('--socket', default=default, type=Path)
    parser.add_argument('--check', action='store_true', help='check the shared socket and project RPC, then exit')
    args = parser.parse_args(argv)
    try:
        asyncio.run(run(args.socket, args.check))
    except (OSError, ImportError, RemoteError, ValueError) as exc:
        with contextlib.suppress(BrokenPipeError):
            emit(dict(type='fatal', message=f'Could not connect to the desktop sharing service: {exc}'))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
