"""Wire constants and key confirmation shared by the board and desktop."""
import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import tempfile

PAIR_CODE_LENGTH = 4
PORT = 41783
# These v1 identifiers also serve previously paired boards and desktops.
PATH = '/agent-rc/v1'
SERVICE = '_agent-rc._tcp.local.'
BOARD = b'lilygo-agent-rc/1/board'
MAC = b'lilygo-agent-rc/1/desktop'
PRIVATE = tuple(ipaddress.IPv4Network(x) for x in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16', '127.0.0.0/8'))


class PairError(Exception):
    pass


def rc_env(name):
    return os.environ.get('CODEX_RC_' + name, os.environ.get('AGENT_RC_' + name))


def existing_or_current(current, legacy):
    """Use earlier installations' state in place, including their private keys."""
    return legacy if not current.exists() and legacy.exists() else current


def is_lan(value):
    try:
        address = ipaddress.IPv4Address(value)
    except (ValueError, TypeError):
        return False
    return any(address in net for net in PRIVATE)


def selector(pin):
    return f'{int(pin[:8], 16) % 100:02d}'


def valid_pair_code(value):
    return isinstance(value, str) and len(value) == PAIR_CODE_LENGTH and value.isascii() and value.isdecimal()


def hex_value(value, size):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{%d}' % (2 * size), value):
        raise PairError('Invalid pairing data. Reconnect and try again.')
    return bytes.fromhex(value)


def proof(key, role, pin):
    # Both peers bind the PAKE key to the certificate of *their* TLS channel.
    # A TLS-terminating relay cannot forward confirmation to a different cert.
    return hmac.digest(key, role + b'/confirm/' + bytes.fromhex(pin), 'sha256').hex()


def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


async def receive(ws, timeout=12):
    raw = await asyncio.wait_for(ws.recv(), timeout)
    if not isinstance(raw, str) or len(raw) > 2048:
        raise PairError('Invalid pairing message.')
    try:
        msg = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise PairError('Invalid pairing message.') from exc
    if not isinstance(msg, dict):
        raise PairError('Invalid pairing message.')
    return msg


def tls_client_context():
    # The first connection uses certificate-bound SPAKE2. Returning clients
    # verify the saved DER fingerprint before sending their device credential.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def peer_pin(ws):
    tls = ws.transport.get_extra_info('ssl_object')
    if tls is None:
        raise PairError('An encrypted connection is required.')
    return hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()


def write_private(path, data):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(mode='wb', dir=path.parent, prefix='.codex-rc-', delete=False)
    try:
        with tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def config_path():
    configured = os.environ.get('XDG_CONFIG_HOME')
    if configured:
        root = Path(configured)
    elif os.name == 'nt':
        root = Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming')
    else:
        root = Path.home() / '.config'
    return existing_or_current(root / 'lilygo-ui-codex-rc' / 'paired.json',
                               root / 'lilygo-ui-agent-rc' / 'paired.json')
