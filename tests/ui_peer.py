#!/usr/bin/env python3
"""Only launched by the renderer tests through the simulator's local transport."""
import json
import sys
import os
from pathlib import Path

state = dict(type='state', projects=[dict(id='repo', name='LILYGO UI')], browsing=False,
             project=None, tasks=[], thread='', turn='', writable=False, messages=[], approvals=[])
def emit(x):
    print(json.dumps(x, ensure_ascii=False), flush=True)
if os.environ.get('CODEX_RC_TEST_PAIR_PEER'):
    hello = json.loads(sys.stdin.readline())
    if hello.get('code') == '0000':  # Wait for the UI to cancel this attempt.
        sys.stdin.read()
        sys.exit(0)
    fixture = os.environ.get('CODEX_RC_TEST_PAIR_RECORD')
    record = Path(fixture) if fixture else None
    if record and record.is_file():
        assert hello == dict(op='reconnect', address='')
    else:
        assert hello == dict(op='pair', code='0427', address='')
        if record:
            record.parent.mkdir(parents=True, exist_ok=True)
            record.write_text(json.dumps(dict(version=1, pin='a'*64, device='b'*32, token='c'*64,
                                              address='127.0.0.1:41783', name='UI peer')))
emit(state)
for line in sys.stdin:
    c = json.loads(line)
    if c['op'] == 'project':
        assert c['project'] == 'repo'
        state.update(browsing=True, project='repo', tasks=[dict(id='shared', title='Verify the device build', status='Awaiting approval')])
    elif c['op'] == 'open':
        assert c['thread'] == 'shared'
        state.update(thread='shared', turn='turn-1', writable=True, title='Verify the device build', status='Awaiting approval',
                     messages=[dict(role='You', text='Check the CM0 build and run the tests.')],
                     approvals=[dict(title='Run command', token='exact', allow=True, deny=True,
                                     detail='Command  ctest --preset host-simulator\n\nWorking directory  /work/lilygo-ui/codex-rc')])
    elif c['op'] == 'decide':
        assert (c['token'], c['choice'], c['thread']) == ('exact', 'allow', 'shared')
        state.update(approvals=[], status='Running')
    elif c['op'] == 'send':
        assert (c['text'], c['thread'], c['turn']) == ('先跑测试', 'shared', 'turn-1')
    else:
        raise AssertionError(c)
    emit(state)
    emit(dict(type='ack', seq=c['seq']))
