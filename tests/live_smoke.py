"""Optional two-client test with a real Codex binary and a local Responses fixture.
Run with the Python from host/install.sh (websockets 15). No model account needed.
"""
import asyncio
import contextlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

from websockets.asyncio.client import unix_connect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'host'))
from bridge import Rpc, session  # noqa: E402


class Responses:
    def __init__(self):
        self.replies = asyncio.Queue()
        self.requests = 0

    async def serve(self, reader, writer):
        try:
            headers = (await reader.readuntil(b'\r\n\r\n')).decode().split('\r\n')
            length = next((int(h.split(':', 1)[1]) for h in headers if h.lower().startswith('content-length:')), 0)
            await reader.readexactly(length)
            if 'POST ' not in headers[0] or '/responses' not in headers[0]:
                writer.write(b'HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
                return
            self.requests += 1
            reply = await asyncio.wait_for(self.replies.get(), 20)
            rid = 'resp_' + uuid.uuid4().hex
            if reply == 'approval':
                item = dict(type='function_call', id='fc_' + rid, call_id='call_' + rid, name='exec_command',
                            arguments=json.dumps(dict(cmd='echo codex-rc-smoke', sandbox_permissions='require_escalated',
                                                      justification='Run the harmless Codex RC integration check?')))
            else:
                item = dict(type='message', id='msg_' + rid, role='assistant', status='completed',
                            content=[dict(type='output_text', text=reply, annotations=[])])
            events = [dict(type='response.created', response=dict(id=rid, status='in_progress')),
                      dict(type='response.output_item.added', output_index=0, item=item),
                      dict(type='response.output_item.done', output_index=0, item=item),
                      dict(type='response.completed', response=dict(id=rid, status='completed', output=[item]))]
            body = ''.join('data: ' + json.dumps(e) + '\n\n' for e in events).encode()
            writer.write(f'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode() + body)
        except (asyncio.IncompleteReadError, asyncio.TimeoutError):
            pass
        finally:
            with contextlib.suppress(ConnectionError):
                await writer.drain()
            writer.close()


async def take(queue, predicate, description):
    async def matches():
        while True:
            value = await queue.get()
            if os.getenv('CODEX_RC_TEST_TRACE') and ('method' in value or value.get('type') == 'state'):
                print('  ', description, value.get('method') or (value['status'], value['turn'], len(value['approvals'])), flush=True)
            if predicate(value):
                return value
    try:
        return await asyncio.wait_for(matches(), 12)
    except asyncio.TimeoutError as exc:
        raise AssertionError('Timed out: ' + description) from exc


async def board_transport(path, work, stdin, board, delivery):
    if '--paired' not in sys.argv:
        async with unix_connect(str(path), uri='ws://localhost/rpc') as device:
            await session(device, stdin, board.put_nowait, delivery=delivery)
        return
    from websockets.asyncio.server import serve
    from lan_server import Access, Gateway, forward, identity
    from bridge import until_first
    directory = work.parent/'pairing'
    directory.mkdir()
    ctx, pin = identity(directory)
    auth = Access(directory, pin)
    gateway = Gateway(auth, lambda ws: forward(ws, path, work.parent/'profile', delivery))
    async with serve(gateway, '127.0.0.1', 0, ssl=ctx, origins=[None]) as server:
        addr = '127.0.0.1:' + str(server.sockets[0].getsockname()[1])
        helper = Path(__file__).resolve().parents[1]/'host/lan_device.py'
        device = await asyncio.create_subprocess_exec(sys.executable, '-I', '-B', str(helper),
            env={**os.environ, 'XDG_CONFIG_HOME': str(directory/'device')}, stdin=-1, stdout=-1, limit=2**21)
        try:
            device.stdin.write((json.dumps(dict(op='pair', address=addr, code=auth.issue()))+'\n').encode())
            await device.stdin.drain()
            async def to_board():
                while line := await device.stdout.readline():
                    board.put_nowait(json.loads(line))
            async def to_helper():
                while line := await stdin.readline():
                    device.stdin.write(line)
                    await device.stdin.drain()
            await until_first(asyncio.create_task(to_board()), asyncio.create_task(to_helper()))
        finally:
            device.stdin.close()
            if device.returncode is None:
                await asyncio.wait_for(device.wait(), 4)


async def exercise(path, work, responses):
    from bridge import deliver_to_desktop
    from desktop_delivery import DesktopDelivery
    events, board, opened = asyncio.Queue(), asyncio.Queue(), asyncio.Queue()
    delivery = DesktopDelivery(work.parent/'desktop.sqlite', opener=opened.put)
    stdin = asyncio.StreamReader()
    async with unix_connect(str(path), uri='ws://localhost/rpc') as desktop:
        rpc = Rpc(desktop)
        reader = asyncio.create_task(rpc.read(events.put_nowait))
        bridge = asyncio.create_task(board_transport(path, work, stdin, board, delivery))
        desktop_delivery = asyncio.create_task(deliver_to_desktop(path, delivery))
        serial = 0
        latest = {}

        async def command(op, **params):
            nonlocal serial, latest
            serial += 1
            stdin.feed_data((json.dumps(dict(seq=serial, op=op, **params))+'\n').encode())
            def finished(msg):
                nonlocal latest
                if msg.get('type') == 'state':
                    latest = msg
                if msg.get('seq') == serial and msg['type'] == 'error':
                    raise AssertionError(f"{op}: {msg['message']}")
                return msg.get('type') == 'ack' and msg['seq'] == serial
            await take(board, finished, op)
            return latest

        try:
            await rpc.call('initialize', clientInfo=dict(name='desktop_test_peer', version='0.1.0'), capabilities=dict(experimentalApi=True))
            await desktop.send('{"method":"initialized"}')
            p = (await rpc.call('project/create', idempotencyKey=str(uuid.uuid4()), name='Shared project', roots=[dict(path=str(work))]))['project']
            state = await take(board, lambda m: any(x['id'] == p['id'] for x in m.get('projects', [])), 'desktop project appears')
            print('PASS desktop project with no tasks appeared on board', flush=True)
            t = (await rpc.call('thread/start', projectId=p['id'], cwd=str(work), approvalPolicy='on-request', sandbox='read-only'))['thread']
            responses.replies.put_nowait('Desktop first turn')
            await rpc.call('turn/start', threadId=t['id'], input=[dict(type='text', text='Start the integration fixture')])
            end = await take(events, lambda m: m['method'] == 'turn/completed', 'first desktop turn')
            assert end['params']['turn']['status'] == 'completed', end['params']['turn'].get('error')
            state = await command('project', project=p['id'])
            assert any(x['id'] == t['id'] for x in state['tasks']), state
            state = await command('open', thread=t['id'])
            assert state['thread'] == t['id'] and any('Desktop first turn' in m['text'] for m in state['messages']), state
            print('PASS same project, thread ID and desktop transcript', flush=True)
            # Desktop creates an approval. Either client can win; the other must see resolution.
            await command('projects')
            responses.replies.put_nowait('approval')
            await rpc.call('turn/start', threadId=t['id'], input=[dict(type='text', text='Run the fixture')])
            request = await take(events, lambda m: 'id' in m and 'requestApproval' in m['method'], 'desktop approval request')
            state = await command('refresh')
            assert any(t['id'] == x['id'] for x in state['waiting']), 'waiting thread missing on home screen'
            state = await command('open', thread=t['id'])
            if not state['approvals']:
                state = await take(board, lambda m: bool(m.get('approvals')), 'late board approval request')
            assert state['approvals'][0]['allow'] and state['approvals'][0]['deny'], state['approvals']
            responses.replies.put_nowait('Approval resolved')
            await command('decide', thread=t['id'], token=state['approvals'][0]['token'], choice='allow')
            await take(events, lambda m: m['method'] == 'serverRequest/resolved' and m['params']['requestId'] == request['id'], 'desktop sees board decision')
            await take(events, lambda m: m['method'] == 'turn/completed','turn after board approval')
            print('PASS desktop request resolved by board, observed on desktop', flush=True)
            state = await take(board, lambda m: m.get('type') == 'state' and not m['turn'], 'idle after decision')
            responses.replies.put_nowait('approval')
            await command('send', thread=t['id'], turn='', text='Second fixture from device')
            request = await take(events, lambda m: 'id' in m and 'requestApproval' in m['method'], 'second desktop approval')
            state = await take(board, lambda m: bool(m.get('approvals')), 'pending board card')
            responses.replies.put_nowait('Both clients agree')
            await desktop.send(json.dumps(dict(id=request['id'], result=dict(decision='accept'))))
            state = await take(board, lambda m: m.get('type') == 'state' and not m['approvals'], 'board drops desktop-resolved card')
            await take(events, lambda m: m['method'] == 'turn/completed', 'turn after desktop approval')
            print('PASS board instruction visible on desktop and desktop decision clears board card', flush=True)
            # Hold the local HTTP response open while steering and interrupting.
            if state['turn']:
                await take(board, lambda m: m.get('type') == 'state' and not m['turn'], 'idle before steer')
            state = await command('send', thread=t['id'], turn='', text='Hold this turn')
            active = state['turn']
            assert active
            await command('send', thread=t['id'], turn=active, text='Updated instruction')
            await command('stop', thread=t['id'], turn=active)
            end = await take(events, lambda m: m['method'] == 'turn/completed', 'desktop observes interrupt')
            assert end['params']['turn']['status'] == 'interrupted'
            print('PASS steer and interrupt on the same live turn', flush=True)
            await command('project', project=p['id'])
            new = await command('new', project=p['id'])
            assert new['thread'] and new['thread'] != t['id'] and not new['turn']
            responses.replies.put_nowait('New task in project')
            await command('send', thread=new['thread'], turn='', text='Start new task')
            async def persisted():
                for _ in range(40):
                    member = await rpc.call('thread/list', projectId=p['id'], modelProviders=[])
                    if any(x['id'] == new['thread'] for x in member['data']):
                        return True
                    await asyncio.sleep(.1)
                return False
            assert await persisted(), 'desktop project list omitted the new task after its first turn'
            assert await asyncio.wait_for(opened.get(), 12) == new['thread']
            thread = (await rpc.call('thread/read', threadId=new['thread'], includeTurns=False))['thread']
            assert thread['name'] == 'Start new task' and thread['threadSource'] == 'user'
            print('PASS first board message is handed to the desktop with the same ID, project and title', flush=True)
        finally:
            stdin.feed_eof()
            for task in (reader, bridge, desktop_delivery):
                task.cancel()
            await asyncio.gather(reader, bridge, desktop_delivery, return_exceptions=True)


async def main():
    responses = Responses()
    http = await asyncio.start_server(responses.serve, '127.0.0.1', 0)
    port = http.sockets[0].getsockname()[1]
    with tempfile.TemporaryDirectory(prefix='arc-', dir='/tmp') as temp:
        root = Path(temp).resolve()
        profile, work = root/'profile', root/'project'
        profile.mkdir(); work.mkdir()
        (profile/'config.toml').write_text(f'''model = "gpt-5.4"
model_provider = "fixture"
[features]
plugins = false
apps = false
[model_providers.fixture]
name = "Local fixture"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
supports_websockets = false
request_max_retries = 0
stream_max_retries = 0
''')
        path = root/'codex.sock'
        with (root/'server.log').open('w') as log:
            binary = os.environ.get('CODEX_RC_TEST_CODEX') or shutil.which('codex')
            proc = await asyncio.create_subprocess_exec(binary,'app-server','--listen','unix://'+str(path),
                cwd=work, env={**os.environ,'CODEX_HOME':str(profile)}, stdout=log, stderr=log)
            try:
                for _ in range(120):
                    if path.is_socket(): break
                    if proc.returncode is not None: raise RuntimeError('Codex stopped')
                    await asyncio.sleep(.05)
                await exercise(path, work, responses)
            except BaseException as exc:
                print('Test failure:',repr(exc),file=sys.stderr)
                print('Fixture requests:', responses.requests, file=sys.stderr)
                print((root/'server.log').read_text()[-3500:], file=sys.stderr)
                raise
            finally:
                if proc.returncode is None: proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), 2)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
                http.close(); await http.wait_closed()


if __name__ == '__main__':
    asyncio.run(main())
