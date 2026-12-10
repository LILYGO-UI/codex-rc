"""DNS-SD advertises an address and a public host selector, never a secret."""
import asyncio
import ipaddress
import socket

from lan_common import PairError, SERVICE, is_lan, selector


def default_address():
    import ifaddr
    choices = []
    for adapter in ifaddr.get_adapters():
        for item in adapter.ips:
            addr = item.ip
            if not isinstance(addr, str) or not is_lan(addr) or ipaddress.ip_address(addr).is_loopback:
                continue
            name = adapter.name.lower()
            if name.startswith(('utun', 'tun', 'tap', 'tailscale', 'docker', 'veth', 'br-', 'bridge', 'llw', 'awdl')):
                continue
            rank = (ipaddress.ip_address(addr).is_link_local, not name.startswith(('en', 'wl', 'eth')), name, addr)
            choices.append((rank, addr))
    if not choices:
        raise PairError('Connect your computer to the local network first.')
    return min(choices)[1]


async def advertise(address, port, fingerprint):
    from zeroconf import IPVersion, ServiceInfo
    from zeroconf.asyncio import AsyncZeroconf
    zc = AsyncZeroconf(interfaces=[address], ip_version=IPVersion.V4Only)
    # v1 boards match the instance prefix as well as the service type.
    name = f'AgentRC-{selector(fingerprint)}-{fingerprint[:16]}'
    info = ServiceInfo(SERVICE, f'{name}.{SERVICE}', addresses=[socket.inet_aton(address)], port=port,
                       properties={'v': '1'}, server=f'arc-{fingerprint[:16]}.local.')
    try:
        await zc.async_register_service(info)
        return zc
    except BaseException:
        await zc.async_close()
        raise


async def discover(route='', fingerprint='', interfaces=None):
    from zeroconf import IPVersion, ServiceStateChange
    from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf
    # New pairs use a unique LAN host. Returning devices can narrow the search by their saved identity.
    prefix = f'agentrc-{route}-{fingerprint[:16]}' if route else 'agentrc-'
    zc = AsyncZeroconf(ip_version=IPVersion.V4Only, **({'interfaces': interfaces} if interfaces else {}))
    changed = asyncio.Event()
    names = set()

    def observe(zeroconf, service_type, name, state_change):
        if name.lower().startswith(prefix):
            if state_change == ServiceStateChange.Removed:
                names.discard(name)
            else:
                names.add(name)
                changed.set()

    browser = AsyncServiceBrowser(zc.zeroconf, SERVICE, handlers=[observe])
    try:
        try:
            await asyncio.wait_for(changed.wait(), 4)
        except asyncio.TimeoutError as exc:
            raise PairError('No computer found. Join the same Wi-Fi network or enter the address shown on your computer.') from exc
        await asyncio.sleep(.25)  # Collect simultaneous matches before submitting any password attempt.
        if len(names) != 1:
            raise PairError('Found multiple computers. Enter the address shown on the one you want to use.')
        info = AsyncServiceInfo(SERVICE, next(iter(names)))
        if await info.async_request(zc.zeroconf, 2000):
            for addr in info.parsed_addresses(IPVersion.V4Only):
                if is_lan(addr) and info.port:
                    return addr, info.port
        raise PairError('Could not find the address. Enter the address shown on your computer.')
    finally:
        await browser.async_cancel()
        await zc.async_close()
