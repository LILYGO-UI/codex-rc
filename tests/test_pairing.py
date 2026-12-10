"""Pairing across real TLS sockets, with temporary desktop/device identities."""
import asyncio
from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'host'))
from lan_common import PairError, config_path, selector
from lan_device import WrongHost, authenticate, channel, connection, endpoint, load_record
from lan_server import Access, Gateway, command, identity, state_dir


class RenameTests(unittest.TestCase):
    def test_reuses_legacy_state_and_prefers_current_state(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            env = {'XDG_CONFIG_HOME': temp, 'LOCALAPPDATA': temp}
            with patch.dict(os.environ, env, clear=True), patch.object(Path, 'home', return_value=base):
                if os.name == 'nt':
                    current_lan = base / 'LilyGo' / 'CodexRC' / 'lan'
                    legacy_lan = base / 'LilyGo' / 'AgentRC' / 'lan'
                else:
                    current_lan = base / '.local/share/lilygo-codex-rc/lan'
                    legacy_lan = base / '.local/share/lilygo-agent-rc/lan'
                current_record = base / 'lilygo-ui-codex-rc' / 'paired.json'
                legacy_record = base / 'lilygo-ui-agent-rc' / 'paired.json'
                self.assertEqual((config_path(), state_dir()), (current_record, current_lan))
                legacy_lan.mkdir(parents=True)
                legacy_record.parent.mkdir()
                legacy_record.touch()
                self.assertEqual((config_path(), state_dir()), (legacy_record, legacy_lan))
                current_lan.mkdir(parents=True)
                current_record.parent.mkdir()
                current_record.touch()
                self.assertEqual((config_path(), state_dir()), (current_record, current_lan))


class PairTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from websockets.asyncio.server import serve
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.record = self.root/'board'/'paired.json'
        ctx, self.pin = identity(self.root)
        self.access = Access(self.root, self.pin)
        self.accepted = 0
        async def echo(ws):
            self.accepted += 1
            async for frame in ws:
                await ws.send(frame)
        self.server = await serve(Gateway(self.access, echo), '127.0.0.1', 0, ssl=ctx, origins=[None])
        self.port = self.server.sockets[0].getsockname()[1]
        self.address = f'127.0.0.1:{self.port}'

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()

    async def test_pair_and_reconnect_and_revoke(self):
        with patch('lan_server.secrets.randbelow', return_value=42) as draw:
            code = self.access.issue()
        draw.assert_called_once_with(10_000)
        self.assertEqual(code, '0042')
        async with connection(dict(op='pair', code=code, address=self.address), self.record) as ws:
            await ws.send('authenticated')
            self.assertEqual(await ws.recv(), 'authenticated')
        record = load_record(self.record)
        self.assertEqual(self.pin, record['pin'])
        self.assertEqual(stat.S_IMODE(self.record.stat().st_mode), 0o600)
        self.assertNotIn(record['token'], self.access.file.read_text())
        self.assertNotIn(code, record.values())
        # Reopen the stored grants and certificate as after a service restart.
        restored = Access(self.root, identity(self.root)[1])
        self.assertEqual(restored.devices, self.access.devices)
        async with connection(dict(op='reconnect'), self.record) as ws:
            await self.access.revoke(record['device'])
            await asyncio.wait_for(ws.wait_closed(), 3)
        with self.assertRaises(PairError):
            async with connection(dict(op='reconnect'), self.record):
                self.fail('revoked grant was accepted')
        with self.assertRaises(PairError):
            async with connection(dict(op='pair', code=code, address=self.address), self.record):
                self.fail('used ticket was accepted')
        self.assertEqual(self.accepted, 2)

    async def test_expiry_rotation_and_attempts(self):
        async def attempt(code):
            async with connection(dict(op='pair', code=code, address=self.address), self.record):
                self.fail('invalid pairing succeeded')
        with patch('lan_server.secrets.randbelow', side_effect=[1234, 1234, 5678]):
            old = self.access.issue()
            code = self.access.issue()
        self.assertNotEqual(old, code)
        with self.assertRaises(PairError):
            await attempt(old)
        self.access.ticket.expires = 0
        with self.assertRaises(PairError):
            await attempt(code)
        code = self.access.issue()
        wrong = code[:-1] + str((int(code[-1])+1)%10)
        for _ in range(5):
            with self.assertRaises(PairError):
                await attempt(wrong)
        with self.assertRaises(PairError):
            await attempt(code)
        self.assertFalse(self.record.exists())
        self.assertEqual(self.accepted, 0)

    async def test_single_winner(self):
        code = self.access.issue()
        async def redeem(i):
            try:
                async with connection(dict(op='pair', address=self.address, code=code), self.root/f'device{i}'):
                    return True
            except PairError:
                return False
        self.assertEqual(sorted(await asyncio.gather(redeem(1), redeem(2))), [False, True])
        self.assertEqual(len(self.access.devices), 1)

    async def test_pin_mismatch_and_address_change(self):
        async with channel(('127.0.0.1', self.port)) as ws:
            with self.assertRaises(WrongHost):
                await authenticate(ws, dict(pin='0'*64))
        code = self.access.issue()
        lookups = []
        async def lookup(route='', pin=''):
            lookups.append((route, pin))
            return '127.0.0.1', self.port
        async with connection(dict(op='pair', code=code), self.record, lookup):
            pass
        self.assertEqual(lookups, [('', '')])
        rec = load_record(self.record)
        rec['address'] = '127.0.0.1:1'
        self.record.write_text(json.dumps(rec))
        async with connection(dict(op='reconnect'), self.record, lookup):
            self.assertEqual(load_record(self.record)['address'], self.address)
        self.assertEqual(lookups, [('', ''), (selector(self.pin), self.pin)])

    async def test_invalid_code_rejected_before_discovery(self):
        locate = AsyncMock()
        for code in ('123', '12345', '12345678', '12a4', '１２３４', 1234, None):
            with self.subTest(code=code), self.assertRaisesRegex(PairError, '4-digit'):
                async with connection(dict(op='pair', code=code), self.record, locate):
                    self.fail('invalid format accepted')
        locate.assert_not_called()

    async def test_cli_prints_full_code_and_detects_old_service(self):
        args = Namespace(action='code', device=None)
        result = dict(address='127.0.0.1', port=self.port, code='0042')
        output = StringIO()
        with patch('lan_server.control_request', return_value=result), redirect_stdout(output):
            await command(args)
            self.assertEqual(output.getvalue().splitlines()[0], 'Pairing code: 0042')
            result['code'] = '12345678'
            with self.assertRaisesRegex(PairError, 'codex-rc pair stop'):
                await command(args)

    def test_manual_address(self):
        self.assertEqual(endpoint('192.168.1.20'), ('192.168.1.20', 41783))
        for bad in ('', '10.1.2.3:', '127.0.0.1:0', '8.8.8.8:555', 'example.invalid', '10.1.2.3:65536'):
            with self.assertRaises(PairError):
                endpoint(bad)


if __name__ == '__main__':
    unittest.main()
