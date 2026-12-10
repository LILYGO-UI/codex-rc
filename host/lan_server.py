#!/usr/bin/env python3
"""Local pairing controls and the authenticated LAN end of Codex RC."""
import argparse
import asyncio
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import ssl
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge
from lan_common import (BOARD, MAC, PAIR_CODE_LENGTH, PATH, PORT, PairError, existing_or_current,
                        hex_value, is_lan, packed, proof, rc_env, receive, valid_pair_code, write_private)
from lan_discovery import advertise, default_address


def identity(directory):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    path = directory / 'identity.pem'
    if not path.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'Codex RC')])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=1))
                .not_valid_after(now+timedelta(days=3650)).sign(key, hashes.SHA256()))
        write_private(path, cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(path))
    pin = x509.load_pem_x509_certificate(path.read_bytes()).fingerprint(hashes.SHA256()).hex()
    return ctx, pin


@dataclass
class Ticket:
    code: str
    expires: float
    attempts: int = 5


class Access:
    def __init__(self, directory, pin):
        self.file = directory / 'devices.json'
        self.pin = pin
        self.devices = json.loads(self.file.read_text()) if self.file.exists() else {}
        self.ticket = None
        self.connections = {}

    def issue(self):
        while True:
            code = f'{secrets.randbelow(10 ** PAIR_CODE_LENGTH):0{PAIR_CODE_LENGTH}d}'
            if self.ticket is None or code != self.ticket.code:
                self.ticket = Ticket(code, time.monotonic() + 300)
                return code

    def reserve(self):
        ticket = self.ticket
        if not ticket or time.monotonic() >= ticket.expires or ticket.attempts <= 0:
            raise PairError('Get a new pairing code on your computer.')
        ticket.attempts -= 1
        return ticket

    def save(self, devices):
        write_private(self.file, packed(devices).encode())
        self.devices = devices

    async def authorize(self, ws, hello):
        from spake2 import SPAKE2_B
        device_id = hex_value(hello.get('device'), 16).hex()
        if hello.get('op') == 'reconnect':
            credential = hex_value(hello.get('token'), 32)
            entry = self.devices.get(device_id, {})
            if not hmac.compare_digest(hashlib.sha256(credential).hexdigest(), entry.get('hash', '')):
                raise PairError('Device authorization is no longer valid. Pair again.')
        elif hello.get('op') == 'pair':
            ticket = self.reserve()
            state = SPAKE2_B(ticket.code.encode('ascii'), idA=BOARD, idB=MAC)
            try:
                msg = state.start()
                key = state.finish(hex_value(hello.get('exchange'), len(msg)))
            except Exception as exc:
                raise PairError('Invalid pairing data.') from exc
            await ws.send(packed(dict(step='challenge', exchange=msg.hex(), proof=proof(key, MAC, self.pin))))
            response = await receive(ws)
            if not hmac.compare_digest(hex_value(response.get('proof'), 32).hex(), proof(key, BOARD, self.pin)):
                raise PairError('The pairing codes do not match.')
            if self.ticket is not ticket or time.monotonic() >= ticket.expires:
                raise PairError('This pairing code has expired. Get a new code on your computer.')
            token = hex_value(response.get('token'), 32)
            if device_id in self.devices:
                raise PairError('This device ID is already in use. Try again.')
            label = ''.join(c for c in str(response.get('name', 'Codex RC'))[:80] if c.isprintable())
            self.save({**self.devices, device_id: dict(hash=hashlib.sha256(token).hexdigest(), name=label or 'Codex RC')})
            self.ticket = None
        else:
            raise PairError('Pair the device first.')
        return device_id

    async def revoke(self, device_id):
        if device_id not in self.devices:
            raise PairError('Device not found.')
        self.save({k: v for k, v in self.devices.items() if k != device_id})
        for ws in tuple(self.connections.get(device_id, ())):
            await ws.close(code=1008, reason='device revoked')


class BoardReader:
    def __init__(self, ws):
        self.ws = ws

    async def readline(self):
        raw = await self.ws.recv()
        if not isinstance(raw, str) or not raw:
            raise PairError('Invalid device command.')
        return raw


async def forward(ws, codex_socket, profile, delivery=None):
    frames = asyncio.Queue(maxsize=32)

    async def write():
        while True:
            await ws.send(await frames.get())

    try:
        async with bridge.connect_app_server(codex_socket, open_timeout=6, max_size=32*1024*1024) as upstream:
            await bridge.until_first(asyncio.create_task(bridge.session(
                upstream, BoardReader(ws), lambda event: frames.put_nowait(bridge.encode(event)), bridge.DesktopIndex(profile), delivery)),
                asyncio.create_task(write()))
    except (OSError, bridge.RemoteError) as exc:
        raise PairError('Connected to your computer. Start the Codex desktop sharing service there.') from exc


class Gateway:
    def __init__(self, access, service):
        self.access, self.service = access, service
        self.handshakes = 0

    async def __call__(self, ws):
        from websockets.exceptions import ConnectionClosed
        if ws.request.path != PATH or not is_lan(ws.remote_address[0]) or self.handshakes >= 12:
            await ws.close(code=1008)
            return
        device_id = None
        try:
            self.handshakes += 1
            try:
                device_id = await self.access.authorize(ws, await receive(ws))
                self.access.connections.setdefault(device_id, set()).add(ws)
            finally:
                self.handshakes -= 1
            await ws.send(packed(dict(step='ready', name=socket.gethostname().split('.')[0])))
            await self.service(ws)
        except PairError as exc:
            with suppress(ConnectionClosed):
                await ws.send(packed(dict(type='fatal', message=str(exc))))
                await ws.close(code=1008)
        except (ConnectionClosed, asyncio.TimeoutError, asyncio.QueueFull):
            pass
        finally:
            if device_id is not None:
                clients = self.access.connections.get(device_id, set())
                clients.discard(ws)
                if not clients:
                    self.access.connections.pop(device_id, None)


class ServiceLock:
    """Keep one LAN service per user, including on Windows."""

    def __init__(self, path):
        self.file = path.open('a+b')
        self.locked = False

    def acquire(self):
        try:
            self.file.seek(0, os.SEEK_END)
            if os.name == 'nt':
                import msvcrt
                if self.file.tell() == 0:
                    self.file.write(b'0')
                    self.file.flush()
                self.file.seek(0)
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            return False
        self.locked = True
        return True

    def close(self):
        if not self.locked:
            self.file.close()
            return
        try:
            self.file.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            self.file.close()
            self.locked = False


def state_dir():
    override = rc_env('LAN_DIR')
    if override:
        return Path(override)
    if os.name == 'nt':
        base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'LilyGo'
        return existing_or_current(base / 'CodexRC' / 'lan', base / 'AgentRC' / 'lan')
    else:
        base = Path.home() / '.local' / 'share'
        return existing_or_current(base / 'lilygo-codex-rc' / 'lan', base / 'lilygo-agent-rc' / 'lan')


def control_path(directory):
    return directory / ('control.json' if os.name == 'nt' else 'control.sock')


async def serve(directory, address, port):
    from websockets.asyncio.server import serve as websocket_server
    os.umask(0o077)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = ServiceLock(directory / 'service.lock')
    if not lock.acquire():
        lock.close()
        return
    try:
        await serve_locked(directory, address, port, websocket_server)
    finally:
        lock.close()


async def serve_locked(directory, address, port, websocket_server):
    address = address or default_address()
    if not is_lan(address):
        raise PairError('Select a LAN IPv4 address on this computer.')
    ctx, pin = identity(directory)
    access = Access(directory, pin)
    profile = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    upstream = rc_env('APP_SERVER_URL') or profile / 'app-server-control' / 'app-server-control.sock'
    delivery = bridge.desktop_delivery.for_profile(profile)
    gateway = Gateway(access, lambda ws: forward(ws, upstream, profile, delivery))
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()

    def stop_from_signal(*_):
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_from_signal)
        except (NotImplementedError, RuntimeError, ValueError):
            try:
                signal.signal(sig, stop_from_signal)
            except (OSError, ValueError):
                pass

    endpoint = dict(address=address, port=port)

    async def local_command(reader, writer):
        try:
            req = json.loads(await asyncio.wait_for(reader.readline(), 3))
            op = req.get('op')
            if op == 'code':
                result = dict(**endpoint, code=access.issue())
            elif op == 'start':
                result = dict(message='The Codex RC pairing service is ready.')
            elif op == 'devices':
                result = dict(**endpoint, devices={i: d['name'] for i, d in access.devices.items()})
            elif op == 'revoke':
                await access.revoke(req.get('id'))
                result = dict(message='Device authorization revoked.')
            elif op == 'stop':
                result = dict(message='The pairing service is stopped.')
            else:
                raise PairError('Unknown action.')
            writer.write((packed(result) + '\n').encode())
            await writer.drain()
            if op == 'stop':
                stop.set()
        except (ValueError, PairError, asyncio.TimeoutError) as exc:
            writer.write((packed(dict(error=str(exc))) + '\n').encode())
        finally:
            writer.close()
            with suppress(Exception):
                await writer.wait_closed()

    control = control_path(directory)
    control.unlink(missing_ok=True)
    async with websocket_server(gateway, address, port, ssl=ctx, origins=[None], max_size=65536,
                                compression=None, open_timeout=8, close_timeout=2):
        zc = None
        control_server = None
        try:
            try:
                zc = await advertise(address, port, pin)
            except (OSError, RuntimeError):
                pass  # The explicit address still works on networks without multicast.

            if os.name == 'nt':
                control_server = await asyncio.start_server(local_command, '127.0.0.1', 0, limit=2048)
                control_port = control_server.sockets[0].getsockname()[1]
                write_private(control, packed(dict(address='127.0.0.1', port=control_port)).encode())
            else:
                control_server = await asyncio.start_unix_server(local_command, str(control), limit=2048)

            async with control_server:
                if delivery is None:
                    await stop.wait()
                else:
                    await bridge.until_first(asyncio.create_task(stop.wait()),
                                             asyncio.create_task(bridge.deliver_to_desktop(upstream, delivery)))
        finally:
            control.unlink(missing_ok=True)
            if zc is not None:
                await zc.async_close()


async def control_request(directory, req):
    if os.name == 'nt':
        control = control_path(directory)
        info = json.loads(control.read_text())
        reader, writer = await asyncio.open_connection(info['address'], int(info['port']))
    else:
        reader, writer = await asyncio.open_unix_connection(str(control_path(directory)))
    try:
        writer.write((packed(req) + '\n').encode())
        await writer.drain()
        return json.loads(await asyncio.wait_for(reader.readline(), 6))
    finally:
        writer.close()
        await writer.wait_closed()


async def command(args):
    directory = state_dir()
    if args.action == 'serve':
        return await serve(directory, args.bind, args.port)
    req = dict(op=args.action, id=args.device)
    try:
        result = await control_request(directory, req)
    except (FileNotFoundError, ConnectionRefusedError, json.JSONDecodeError, OSError):
        if args.action not in ('start', 'code'):
            raise PairError('The pairing service is stopped.')
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        cmd = [sys.executable, '-I', '-B', str(Path(__file__).resolve()), 'serve', '--port', str(args.port)]
        if args.bind:
            cmd.extend(['--bind', args.bind])
        log_path = directory / 'service.log'
        with log_path.open('ab') as log:
            options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log)
            if os.name == 'nt':
                options['creationflags'] = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
            else:
                options['start_new_session'] = True
            child = subprocess.Popen(cmd, **options)
        for _ in range(80):
            await asyncio.sleep(.1)
            try:
                result = await control_request(directory, req)
                break
            except (FileNotFoundError, ConnectionRefusedError, json.JSONDecodeError, OSError):
                if child.poll() not in (None, 0):
                    raise PairError(f'The service could not start. See {log_path}')
        else:
            raise PairError(f'The service timed out during startup. See {log_path}')
    if 'error' in result:
        raise PairError(result['error'])
    if 'code' in result:
        code = result['code']
        if not valid_pair_code(code):
            raise PairError('Run codex-rc pair stop to stop the older pairing service, then get a new code.')
        print(f"Pairing code: {code}\nValid for 5 minutes, single use\nAddress: {result['address']}:{result['port']}")
    elif 'devices' in result:
        print('\n'.join(f'{i}  {name}' for i, name in result['devices'].items()) or 'No paired devices yet.')
    else:
        print(result['message'])


def main(argv=None):
    parser = argparse.ArgumentParser(prog='codex-rc pair', description='Show a pairing code or manage paired devices.')
    parser.add_argument('action', nargs='?', default='code', choices=('code','start','devices','revoke','stop','serve'),
                        help='default: code')
    parser.add_argument('device', nargs='?', help='ID of the device to revoke')
    parser.add_argument('--bind', help='LAN IPv4 address to use when starting the service')
    parser.add_argument('--port', type=int, default=PORT)
    try:
        asyncio.run(command(parser.parse_args(argv)))
    except (OSError, ImportError, PairError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
