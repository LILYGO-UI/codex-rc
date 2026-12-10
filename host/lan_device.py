#!/usr/bin/env python3
"""Board-side transport. The LVGL process exchanges JSON lines over private stdio."""
import asyncio
from contextlib import asynccontextmanager
import hmac
import inspect
import json
import os
from pathlib import Path
import secrets
import socket
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lan_common import BOARD, MAC, PAIR_CODE_LENGTH, PATH, PORT, PairError, config_path, hex_value, is_lan, packed, peer_pin, proof, receive, selector, tls_client_context, valid_pair_code, write_private
from lan_discovery import discover


def endpoint(text):
    addr, sep, port = text.strip().partition(':')
    if not is_lan(addr) or (sep and (not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535)):
        raise PairError('Enter the LAN IPv4 address and port shown on your computer.')
    return addr, int(port) if sep else PORT


class WrongHost(PairError):
    pass


@asynccontextmanager
async def channel(address):
    try:
        from websockets.asyncio.client import connect
    except ImportError:  # Debian builds with the legacy asyncio API.
        from websockets.legacy.client import connect
    addr, port = address
    options = dict(ssl=tls_client_context(), open_timeout=5, close_timeout=2,
                   compression=None, max_size=2*1024*1024)
    if 'proxy' in inspect.signature(connect).parameters:
        options['proxy'] = None
    async with connect(f'wss://{addr}:{port}{PATH}', **options) as ws:
        yield ws


async def step(ws, expected):
    msg = await receive(ws)
    if msg.get('type') == 'fatal':
        raise PairError(str(msg.get('message', 'Connection refused.'))[:200])
    if msg.get('step') != expected:
        raise PairError('Invalid connection message from your computer.')
    return msg


async def register(ws, code, pin):
    from spake2 import SPAKE2_A
    state = SPAKE2_A(code.encode('ascii'), idA=BOARD, idB=MAC)
    msg = state.start()
    device = secrets.token_hex(16)
    await ws.send(packed(dict(op='pair', device=device, exchange=msg.hex())))
    challenge = await step(ws, 'challenge')
    try:
        key = state.finish(hex_value(challenge.get('exchange'), len(msg)))
    except Exception as exc:
        raise PairError('Could not verify the pairing information from your computer.') from exc
    if not hmac.compare_digest(hex_value(challenge.get('proof'), 32).hex(), proof(key, MAC, pin)):
        raise PairError(f'Pairing code mismatch. Check the {PAIR_CODE_LENGTH} digits shown on your computer.')
    token = secrets.token_hex(32)
    await ws.send(packed(dict(proof=proof(key, BOARD, pin), token=token, name=socket.gethostname())))
    ready = await step(ws, 'ready')
    return dict(version=1, pin=pin, device=device, token=token, name=str(ready.get('name', 'Computer'))[:80])


async def authenticate(ws, record):
    if not hmac.compare_digest(peer_pin(ws), record['pin']):
        raise WrongHost('The computer at this address has changed. Verify its identity before pairing again.')
    await ws.send(packed(dict(op='reconnect', device=record['device'], token=record['token'])))
    await step(ws, 'ready')


def load_record(path):
    try:
        value = json.loads(path.read_text())
        if value['version'] != 1:
            raise ValueError()
        for key, size in (('pin', 32), ('device', 16), ('token', 32)):
            hex_value(value[key], size)
        endpoint(value['address'])
        return value
    except (OSError, KeyError, TypeError, ValueError, PairError) as exc:
        raise PairError('Enter the pairing code from your computer first.') from exc


@asynccontextmanager
async def connection(initial, path, locate=discover):
    # Keep retry handling outside the active session. Reconnection never
    # replays commands or approval decisions after the connection is lost.
    explicit = initial.get('address', '').strip()
    op = initial.get('op')
    if op == 'pair':
        code = initial.get('code')
        if isinstance(code, str):
            code = code.replace(' ', '')
        if not valid_pair_code(code):
            raise PairError(f'Enter the {PAIR_CODE_LENGTH}-digit pairing code shown on your computer.')
        target = endpoint(explicit) if explicit else await locate()
        async with channel(target) as ws:
            record = await register(ws, code, peer_pin(ws))
            record['address'] = f'{target[0]}:{target[1]}'
            write_private(path, packed(record).encode())
            yield ws
        return
    if op != 'reconnect':
        raise PairError('Unknown connection method.')
    record = load_record(path)
    target = endpoint(explicit or record['address'])
    from contextlib import AsyncExitStack
    async with AsyncExitStack() as stack:
        try:
            ws = await stack.enter_async_context(channel(target))
            await authenticate(ws, record)
        except (OSError, asyncio.TimeoutError, WrongHost):
            if explicit:
                raise
            await stack.aclose()
            target = await locate(selector(record['pin']), record['pin'])
            ws = await stack.enter_async_context(channel(target))
            await authenticate(ws, record)
        current = f'{target[0]}:{target[1]}'
        if record['address'] != current:
            record['address'] = current
            write_private(path, packed(record).encode())
        yield ws


async def run():
    stdin = asyncio.StreamReader(limit=65536)
    await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(stdin), sys.stdin.buffer)
    first = await stdin.readline()
    if not first:
        return
    async with connection(json.loads(first), config_path()) as ws:
        async def incoming():
            async for frame in ws:
                if not isinstance(frame, str):
                    raise PairError('Invalid message from your computer.')
                # One websocket message is one stdio record.
                print(packed(json.loads(frame)), flush=True)

        async def outgoing():
            while True:
                raw = await stdin.readline()
                if not raw:
                    return
                await ws.send(raw.decode().strip())

        tasks = [asyncio.create_task(incoming()), asyncio.create_task(outgoing())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        asyncio.run(run())
    except Exception as exc:
        if isinstance(exc, PairError):
            message = str(exc)
        elif isinstance(exc, ImportError):
            message = 'Pairing components are missing. Check the Codex RC Python dependencies.'
        else:
            message = 'Disconnected. Check Wi-Fi and the pairing service on your computer.'
        print(packed(dict(type='fatal', message=message)), flush=True)
        sys.exit(1)
