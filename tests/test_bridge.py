import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, call
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'host'))
from bridge import Controller, DesktopIndex, RemoteError  # noqa: E402


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.rpc = AsyncMock()
        self.controller = Controller(self.rpc, lambda state: None)
        self.controller.thread = 'desk'
        self.controller.turn = 'turn1'
        self.controller.subscribed = True
        self.controller.writable = True

    def request(self, method='item/commandExecution/requestApproval', request_id=41, **extra):
        params = dict(threadId='desk', turnId='turn1', itemId='item1', **extra)
        self.controller.event(dict(id=request_id, method=method, params=params))
        return self.controller.snapshot()['approvals'][-1]

    async def decide(self, token, choice):
        return await self.controller.command(dict(op='decide', thread='desk', token=token, choice=choice))

    async def test_approval_consumed_once_and_exact_original_id(self):
        a = self.request(command='make test', request_id='req/02', availableDecisions=['accept', 'cancel'])
        self.assertEqual((a['title'], a['detail'], a['denial']), ('Run command', 'Command  make test', 'cancel'))
        await self.decide(a['token'], 'deny')
        self.assertEqual(json.loads(self.rpc.ws.send.await_args.args[0]), dict(id='req/02', result=dict(decision='cancel')))
        with self.assertRaises(RemoteError):
            await self.decide(a['token'], 'allow')
        self.assertEqual(self.rpc.ws.send.await_count, 1)

    async def test_desktop_wins_and_stale_turn_does_not_send(self):
        a = self.request(command='make test')
        self.controller.event(dict(method='serverRequest/resolved', params=dict(threadId='desk', requestId=41)))
        with self.assertRaises(RemoteError):
            await self.decide(a['token'], 'allow')
        with self.assertRaises(RemoteError):
            await self.controller.command(dict(op='send', thread='desk', turn='old', text='follow up'))
        self.rpc.ws.send.assert_not_awaited()
        self.rpc.call.assert_not_awaited()

    async def test_scoped_permissions_and_file_details(self):
        a = self.request('item/permissions/requestApproval', permissions={'network': {'enabled': True}})
        self.assertEqual(a['title'], '本轮权限')  # Scope marker understood by older board clients.
        await self.decide(a['token'], 'allow')
        self.assertEqual(json.loads(self.rpc.ws.send.await_args.args[0])['result'],
                         dict(scope='turn', permissions={'network': {'enabled': True}}))
        a = self.request('item/fileChange/requestApproval')
        self.assertFalse(a['allow'])
        self.controller.item(dict(type='fileChange', id='item1', changes=[dict(path='main.cpp')]))
        a = self.request('item/fileChange/requestApproval')
        self.assertTrue(a['allow'])
        self.assertIn('main.cpp', a['detail'])
        a = self.request('item/fileChange/requestApproval', grantRoot='/tmp')
        self.assertFalse(a['allow'])

    async def test_unsupported_and_truncated_requests(self):
        a = self.request('item/tool/requestUserInput', questions=['sensitive details'])
        self.assertFalse(a['allow'] or a['deny'])
        self.assertNotIn('sensitive details', a['detail'])
        a = self.request(command='echo ok', reason='x' * 3500)
        self.assertFalse(a['allow'])
        a = self.request(command='echo ok', availableDecisions=['acceptForSession'])
        self.assertFalse(a['allow'] or a['deny'])

    async def test_status_is_not_an_approval(self):
        self.controller.event(dict(method='thread/status/changed', params=dict(threadId='desk', status=dict(type='active', activeFlags=['waitingOnApproval']))))
        self.assertEqual(self.controller.thread_status, '等待审批')
        self.assertEqual(self.controller.snapshot()['approvals'], [])

    async def test_project_ids_order_paging_and_unassigned(self):
        async def call(method, **p):
            if method == 'project/list':
                if p['cursor'] is None:
                    return dict(data=[dict(id='p1', name='same', roots=[])], nextCursor='next')
                return dict(data=[dict(id='p2', name='same', roots=[])])
            if method == 'thread/list':
                if p['projectId'] == 'p2':
                    return dict(data=[dict(id='existing', name='task', status={'type':'idle'})], nextCursor='older' if not p['cursor'] else None)
                self.assertIsNone(p['projectId'])
            return dict(data=[])
        self.rpc.call.side_effect = call
        self.controller.reset_thread()
        await self.controller.catalog()
        self.assertEqual([x['id'] for x in self.controller.snapshot()['projects']], ['p1', 'p2'])
        await self.controller.command(dict(op='project', project='p2'))
        self.assertTrue(self.controller.more)
        await self.controller.command(dict(op='more'))
        self.assertFalse(self.controller.more)
        await self.controller.command(dict(op='project', project=None))
        self.assertEqual(self.controller.tasks, [])

    async def test_pre_migration_memberships_and_native_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp).resolve()
            document = {'app-server-project-id-by-legacy-project-id-by-host': {'local:'+str(profile): {'old-p': 'p'}},
                        'thread-project-assignments': {t: {'projectKind': 'local', 'projectId': 'old-p'}
                                                       for t in ('legacy', 'moved', 'removed', 'external')},
                        'thread-project-membership-host-ids': {'external': 'other-host'},
                        'projectless-thread-ids': ['removed']}
            (profile/'.codex-global-state.json').write_text(json.dumps(document))
            self.controller.desktop_index = DesktopIndex(profile)
            projects = [{'id': 'p', 'name': 'one'}, {'id': 'q', 'name': 'two'}]
            def row(tid, pid=None):
                return dict(id=tid, name=tid, projectId=pid, status={'type':'notLoaded'}, updatedAt=4)
            async def call(method, **p):
                self.assertEqual(method, 'thread/list')
                self.assertFalse(p['archived'])
                rows = {'p':[row('native','p')], 'q':[row('moved','q')],
                        None:[row(t) for t in ('legacy','removed','external','other')]}[p['projectId']]
                return dict(data=rows)
            self.rpc.call.side_effect = call
            for pid, expected in [('p', {'native','legacy'}), ('q', {'moved'}), (None, {'removed','external','other'})]:
                self.controller.project = pid
                tasks, more = await self.controller.project_tasks(projects)
                self.assertFalse(more)
                self.assertEqual({t['id'] for t in tasks}, expected)
            self.assertEqual(self.rpc.call.await_count, 3)

    async def test_interleaved_completion_and_turn_start_reply(self):
        self.controller.turn = ''
        async def call(method, **p):
            self.controller.event(dict(method='turn/started', params=dict(threadId='desk', turn={'id': 'fast'})))
            self.controller.event(dict(method='turn/completed', params=dict(threadId='desk', turn={'id': 'fast'})))
            return dict(turn={'id': 'fast', 'status': 'inProgress'})
        self.rpc.call.side_effect = call
        await self.controller.command(dict(op='send', thread='desk', turn='', text='run'))
        self.assertEqual(self.controller.turn, '')


class HistoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.rpc = AsyncMock()
        self.ctrl = Controller(self.rpc, lambda state: None)
        self.ctrl.browsing = True
        self.ctrl.tasks = [dict(id='history')]
        self.read = call('thread/read', threadId='history', includeTurns=False)
        self.page = call('thread/turns/list', threadId='history', limit=4, itemsView='full', sortDirection='desc')
        self.resume = call('thread/resume', threadId='history', excludeTurns=True)
        self.stored = dict(thread=dict(id='history', name='历史对话', status=dict(type='notLoaded'), canAcceptDirectInput=None))
        self.live = dict(thread=dict(id='history', name='历史对话', status=dict(type='idle'), canAcceptDirectInput=True))
        self.turns = dict(data=[dict(id='turn', status='completed', items=[dict(id='reply', type='agentMessage', text='已保存的回复')])])
        self.busy = RemoteError('thread history already has an active writer')

    async def open(self):
        await self.ctrl.command(dict(op='open', thread='history'))

    async def send(self, turn=''):
        await self.ctrl.command(dict(op='send', thread='history', turn=turn, text='继续'))

    async def test_browse_external_history_then_attempt_input(self):
        self.turns['data'][0]['status'] = 'inProgress'
        self.rpc.call.side_effect = [self.stored, self.turns, self.busy]
        await self.open()
        self.assertEqual(self.rpc.call.await_args_list, [self.read, self.page])
        self.assertEqual(self.ctrl.snapshot()['messages'], [dict(role='Codex', text='已保存的回复')])
        # Persisted turn state and stray events cannot grant live controls.
        self.ctrl.event(dict(method='turn/started', params=dict(threadId='history', turn=dict(id='turn'))))
        self.ctrl.event(dict(id=4, method='item/commandExecution/requestApproval',
                             params=dict(threadId='history', turnId='turn', itemId='item', command='test')))
        self.assertEqual(self.ctrl.turn, '')
        self.assertEqual(self.ctrl.snapshot()['approvals'], [])
        with self.assertRaises(RemoteError):
            await self.ctrl.command(dict(op='stop', thread='history', turn='turn'))
        with self.assertRaisesRegex(RemoteError, 'Instruction not sent'):
            await self.send()
        state = self.ctrl.snapshot()
        self.assertEqual((state['thread'], state['title'], state['messages'][0]['text']), ('history', '历史对话', '已保存的回复'))
        self.assertIn('Read-only', state['status'])
        self.assertFalse(state['writable'])
        await self.ctrl.leave()
        self.assertEqual(self.rpc.call.await_args_list, [self.read, self.page, self.resume])

    async def test_loaded_thread_can_become_busy_before_resume(self):
        self.rpc.call.side_effect = [self.live, self.busy, self.turns]
        await self.open()
        self.assertIn('Read-only', self.ctrl.thread_status)
        self.assertFalse(self.ctrl.writable)
        self.assertEqual(self.ctrl.snapshot()['messages'][0]['text'], '已保存的回复')
        await self.ctrl.leave()
        self.assertEqual(self.rpc.call.await_args_list, [self.read, self.resume, self.page])

    async def test_first_send_joins_same_thread_and_rechecks_turn(self):
        self.rpc.call.side_effect = [self.stored, self.turns, self.live, self.turns, {}, {}]
        await self.open()
        self.turns['data'][0]['status'] = 'inProgress'  # Someone started a turn after the history was opened.
        with self.assertRaisesRegex(RemoteError, 'The turn changed'):
            await self.send()
        self.assertEqual(self.rpc.call.await_args_list, [self.read, self.page, self.resume, self.page])
        self.assertEqual(self.ctrl.turn, 'turn')
        await self.send('turn')
        self.rpc.call.assert_awaited_with('turn/steer', threadId='history', expectedTurnId='turn',
                                          input=[dict(type='text', text='继续')])
        await self.ctrl.leave()
        self.rpc.call.assert_awaited_with('thread/unsubscribe', threadId='history')

    async def test_failed_join_history_read_releases_subscription_and_allows_retry(self):
        self.rpc.call.side_effect = [self.stored, self.turns, self.live, RemoteError('page unavailable'), {},
                                     self.live, self.turns, dict(turn=dict(id='next', status='inProgress'))]
        await self.open()
        with self.assertRaisesRegex(RemoteError, 'page unavailable'):
            await self.send()
        self.rpc.call.assert_awaited_with('thread/unsubscribe', threadId='history')
        self.assertEqual(self.ctrl.snapshot()['messages'], [dict(role='Codex', text='已保存的回复')])
        await self.send()
        self.assertEqual(self.ctrl.turn, 'next')
        self.rpc.call.assert_awaited_with('turn/start', threadId='history', input=[dict(type='text', text='继续')])

    async def test_unrelated_resume_error_is_reported(self):
        self.rpc.call.side_effect = [self.live, RemoteError('cannot load thread')]
        with self.assertRaisesRegex(RemoteError, 'cannot load thread'):
            await self.open()
        self.assertEqual(self.ctrl.thread, '')
        self.assertEqual(self.rpc.call.await_args_list, [self.read, self.resume])


class DesktopDeliveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from desktop_delivery import DesktopDelivery
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.clock = 100.0
        self.opener = AsyncMock()
        self.delivery = DesktopDelivery(Path(tmp.name)/'desktop.sqlite', self.opener, lambda: self.clock)
        self.rpc = AsyncMock()
        self.tid = str(uuid4())
        self.delivery.created(self.tid)

    async def test_draft_disconnect_then_durable_first_message_once(self):
        self.clock += 3
        self.rpc.call.return_value = {'thread': {'id': self.tid, 'path': None}}
        await self.delivery.deliver(self.rpc, self.tid)
        self.opener.assert_not_awaited()
        self.delivery.accepted(self.tid, '第一条  指令')
        self.rpc.call.side_effect = [{'thread': {'id': self.tid, 'path': '/sessions/test'}},
                                     {'data': [{'id': 'turn'}]}, {}]
        from desktop_delivery import DesktopDelivery
        after_disconnect = DesktopDelivery(self.delivery.path, self.opener, lambda: self.clock)
        await after_disconnect.deliver(self.rpc, self.tid)
        self.rpc.call.assert_awaited_with('thread/name/set', threadId=self.tid, name='第一条 指令')
        self.delivery.accepted(self.tid, '继续')
        await self.delivery.deliver(self.rpc, self.tid)
        self.opener.assert_awaited_once_with(self.tid)
        self.assertEqual(after_disconnect.due(), [])

    async def test_retry_keeps_desktop_name_and_never_hands_off_existing_task(self):
        other = str(uuid4())
        self.delivery.accepted(other, '现有任务')
        self.assertIsNone(self.delivery.claim(other))
        self.delivery.accepted(self.tid, '第一条')
        async def read(method, **params):
            if method == 'thread/read':
                return {'thread': {'id': self.tid, 'path': '/sessions/test', 'name': '电脑端命名'}}
            self.assertEqual(method, 'thread/turns/list')
            return {'data': [{}]}
        self.rpc.call.side_effect = read
        self.opener.side_effect = [OSError('temporarily unavailable'), None]
        with self.assertLogs('desktop_delivery', level='WARNING'):
            await self.delivery.deliver(self.rpc, self.tid)
        self.clock += 31
        await self.delivery.deliver(self.rpc, self.tid)
        self.assertEqual(self.opener.await_count, 2)
        self.assertEqual(self.delivery.due(), [])


if __name__ == '__main__':
    unittest.main()
