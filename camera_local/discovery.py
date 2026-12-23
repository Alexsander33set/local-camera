"""Bounded, credential-free ONVIF, Yoosee and RTSP discovery on a selected LAN."""
from concurrent.futures import ThreadPoolExecutor
import os
import ipaddress
import json
import subprocess
import re
import select
import socket
import struct
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from catalog import identity, valid_mac
import yoosee_discovery

D = 'http://schemas.xmlsoap.org/ws/2005/04/discovery'
A = 'http://schemas.xmlsoap.org/ws/2004/08/addressing'
S = 'http://www.w3.org/2003/05/soap-envelope'
PRIVATE = tuple(ipaddress.ip_network(x) for x in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))


def windows_rows(command):
    shell = os.path.join(os.environ['SystemRoot'], 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    try:
        data = subprocess.check_output([shell, '-NoProfile', '-NonInteractive', '-Command',
            "$ErrorActionPreference='Stop'; ConvertTo-Json -Compress -InputObject @(" + command + ")"],
            stderr=subprocess.DEVNULL, timeout=6, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        rows = json.loads(data)
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError
        return rows
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def reachable_macs(interface):
    if os.name == 'nt':
        if not re.fullmatch(r'if[0-9]{1,10}', interface):
            return {}
        rows = windows_rows('Get-NetNeighbor -AddressFamily IPv4 -State Reachable -InterfaceIndex '
                            + interface[2:] + ' | Select-Object IPAddress,LinkLayerAddress')
        result = {}
        for row in rows or []:
            if not isinstance(row.get('LinkLayerAddress'), str) or not isinstance(row.get('IPAddress'), str):
                continue
            mac = row['LinkLayerAddress'].lower().replace('-', ':')
            if valid_mac(mac):
                result[row['IPAddress']] = mac
        return result
    # Only fresh IPv4 neighbors on the interface used for this discovery.
    try:
        output = subprocess.check_output(['ip', '-j', '-4', 'neigh', 'show', 'dev', interface, 'nud', 'reachable'],
                                         stderr=subprocess.DEVNULL, timeout=2)
        return {row['dst']: row['lladdr'] for row in json.loads(output) if valid_mac(row.get('lladdr'))}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        return {}


# Avoid loading the NetTCPIP cmdlet and its CIM provider on every catalog refresh.
WINDOWS_ADDRESSES = """
foreach ($adapter in [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
    if ($adapter.OperationalStatus -ne 'Up' -or !$adapter.Supports('IPv4')) { continue }
    $properties = $adapter.GetIPProperties()
    $index = $properties.GetIPv4Properties().Index
    foreach ($ip in $properties.UnicastAddresses) {
        if ($ip.Address.AddressFamily -eq 'InterNetwork' -and $ip.DuplicateAddressDetectionState -eq 'Preferred') {
            [pscustomobject]@{InterfaceIndex=$index; IPAddress=$ip.Address.ToString(); Mask=$ip.IPv4Mask.ToString()}
        }
    }
}
"""


def interfaces():
    result = []
    if os.name == 'nt':
        rows = windows_rows(WINDOWS_ADDRESSES)
        if rows is None:
            raise ValueError('Não foi possível listar as redes. Confira as permissões do aplicativo e tente novamente.')
        for row in rows:
            if type(row.get('InterfaceIndex')) is not int or not isinstance(row.get('IPAddress'), str) or not isinstance(row.get('Mask'), str):
                raise ValueError('Dados de rede inválidos.')
            address = str(ipaddress.IPv4Address(row['IPAddress']))
            network = ipaddress.ip_network(f"{address}/{row['Mask']}", strict=False)
            if any(network.subnet_of(n) for n in PRIVATE):
                result.append({'name': f"if{row['InterfaceIndex']}", 'address': address, 'network': str(network)})
        return result
    import fcntl
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for _, name in socket.if_nameindex():
            try:
                request = struct.pack('256s', name.encode()[:15])
                flags = struct.unpack('H', fcntl.ioctl(sock, 0x8913, request)[16:18])[0]
                if not flags & 1 or not flags & 0x40 or not flags & 0x1000 or flags & 8:  # up, running, multicast, not loopback
                    continue
                address = socket.inet_ntoa(fcntl.ioctl(sock, 0x8915, request)[20:24])
                mask = socket.inet_ntoa(fcntl.ioctl(sock, 0x891b, request)[20:24])
                network = ipaddress.ip_network(f'{address}/{mask}', strict=False)
                if any(network.subnet_of(n) for n in PRIVATE):
                    result.append({'name': name, 'address': address, 'network': str(network)})
            except (OSError, ValueError):
                continue
    return result


def parse(data, sender, network, message_id):
    """Ignore unsolicited/malformed replies and URLs pointing anywhere but the sender."""
    if len(data) > 32768 or b'<!' in data or b'\x00' in data:
        return []
    try:
        addr = ipaddress.ip_address(sender)
        net = ipaddress.ip_network(network)
        if addr not in net or addr in (net.network_address, net.broadcast_address):
            return []
        root = ET.fromstring(data)
        if root.findtext(f'{{{S}}}Header/{{{A}}}RelatesTo') != message_id:
            return []
        result = []
        for match in root.findall(f'{{{S}}}Body/{{{D}}}ProbeMatches/{{{D}}}ProbeMatch')[:32]:
            epr = identity(match.findtext(f'{{{A}}}EndpointReference/{{{A}}}Address'))
            for value in (match.findtext(f'{{{D}}}XAddrs') or '').split()[:8]:
                url = urllib.parse.urlsplit(value)
                if (url.scheme != 'http' or url.hostname != sender or url.username or url.password
                        or url.query or url.fragment or not url.path.startswith('/onvif/')
                        or len(url.path) > 256 or any(ord(c) < 33 for c in value)):
                    continue
                port = url.port or 80
                if not 1 <= port <= 65535:
                    continue
                result.append({'host': sender, 'onvif_port': port, 'identity': epr, 'source': 'onvif',
                               'device_path': url.path})
                break
        return result
    except (ET.ParseError, ValueError, TypeError):
        return []


def rtsp_network(selected):
    network = ipaddress.ip_network(selected['network'])
    # Never sweep a /16 or a VPN's entire private address space.
    return network if network.num_addresses <= 256 else ipaddress.ip_network(selected['address'] + '/24', strict=False)


def probe_rtsp(host, address, ports, deadline):
    """Recognize the RTSP protocol, not just an open port; never authenticate."""
    for port in ports:
        if time.monotonic() >= deadline:
            break
        try:
            with socket.create_connection((host, port), timeout=.4, source_address=(address, 0)) as sock:
                sock.settimeout(.4)
                sock.sendall(b'OPTIONS * RTSP/1.0\r\nCSeq: 1\r\nUser-Agent: camera-local-discovery\r\n\r\n')
                data = b''
                while len(data) < 4096 and b'\r\n\r\n' not in data and time.monotonic() < deadline:
                    chunk = sock.recv(4096 - len(data))
                    if not chunk:
                        break
                    data += chunk
                if re.match(rb'RTSP/1\.[01] [1-5][0-9]{2}(?: |\r)', data):
                    return {'host': host, 'rtsp_port': port, 'identity': '', 'source': 'rtsp'}
        except OSError:
            continue
    return None


def discover_rtsp(selected, ports=(554,)):
    network = rtsp_network(selected)
    if not any(network.subnet_of(n) for n in PRIVATE):
        return []
    # At most 254 destinations, two ports, 32 workers and seven seconds.
    ports = tuple(dict.fromkeys(ports))[:2]
    if not ports or any(type(p) is not int or not 1 <= p <= 65535 for p in ports):
        raise ValueError('Portas de busca inválidas.')
    deadline = time.monotonic() + 7
    hosts = [str(ip) for ip in network.hosts() if str(ip) != selected['address']][:254]
    with ThreadPoolExecutor(max_workers=32) as pool:
        results = pool.map(lambda host: probe_rtsp(host, selected['address'], ports, deadline), hosts)
        return [result for result in results if result][:32]


def merge_results(results):
    """Merge protocol evidence by host without hiding conflicting identities."""
    by_host = {}
    for item in results:
        old = by_host.get(item['host'])
        if old is None:
            by_host[item['host']] = dict(item)
            continue
        for key in ('identity', 'yoosee_id'):
            if old.get(key) and item.get(key) and old[key] != item[key]:
                old['identity_conflict'] = True
            elif item.get(key):
                old[key] = item[key]
        for key in ('onvif_port', 'rtsp_port', 'device_path'):
            if key in item:
                old[key] = item[key]
        if item.get('duplicate_identity') or item.get('identity_conflict'):
            old['identity_conflict'] = True
        if old.get('yoosee_id') and old.get('source') == 'rtsp':
            old['source'] = 'yoosee'
    return sorted(by_host.values(), key=lambda d: ipaddress.ip_address(d['host']))[:32]


def discover(interface_name, timeout=4, include_rtsp=True, rtsp_ports=(554,), recovery_ports=None):
    selected = next((i for i in interfaces() if i['name'] == interface_name), None)
    if selected is None:
        raise ValueError('Rede indisponível. Escolha uma interface local ativa.')
    # Both discovery protocols are credential-free and bounded; isolate failures.
    with ThreadPoolExecutor(max_workers=2) as pool:
        onvif = pool.submit(_discover_onvif, selected, timeout)
        yoosee = pool.submit(yoosee_discovery.discover, selected, min(max(timeout, 1), 5))
        results = []
        for future in (onvif, yoosee):
            try:
                results.extend(future.result())
            except (OSError, ValueError):
                continue
    if include_rtsp:
        results.extend(discover_rtsp(selected, rtsp_ports))
    merged = merge_results(results)
    if include_rtsp and recovery_ports:
        # Keep extra ports off the subnet sweep. Only check the matching Yoosee host.
        deadline = time.monotonic() + 1
        with ThreadPoolExecutor(max_workers=16) as pool:
            checks = []
            for item in merged:
                port = recovery_ports.get(item.get('yoosee_id'))
                if not port or item.get('rtsp_port') == port or item.get('duplicate_identity') or item.get('identity_conflict'):
                    continue
                check = pool.submit(probe_rtsp, item['host'], selected['address'], (port,), deadline)
                checks.append((item, check))
            for item, check in checks:
                reply = check.result()
                if reply:
                    item['rtsp_port'] = reply['rtsp_port']
    return merged


def _discover_onvif(selected, timeout):
    message_id = 'urn:uuid:' + str(uuid.uuid4())
    payload = (f'<s:Envelope xmlns:s="{S}" xmlns:a="{A}" xmlns:d="{D}" '
               'xmlns:dn="http://www.onvif.org/ver10/network/wsdl">'
               f'<s:Header><a:MessageID>{message_id}</a:MessageID>'
               f'<a:ReplyTo><a:Address>{A}/role/anonymous</a:Address></a:ReplyTo>'
               f'<a:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To>'
               f'<a:Action>{D}/Probe</a:Action></s:Header>'
               '<s:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types>'
               '</d:Probe></s:Body></s:Envelope>').encode()
    found = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((selected['address'], 0))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(selected['address']))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        sock.setblocking(False)
        deadline = time.monotonic() + min(max(timeout, 1), 5)
        sock.sendto(payload, ('239.255.255.250', 3702))
        resend = time.monotonic() + 1
        packets = 0
        while time.monotonic() < deadline and packets < 256:
            if resend and time.monotonic() >= resend:
                sock.sendto(payload, ('239.255.255.250', 3702)); resend = None
            if not select.select([sock], [], [], min(.2, max(0, deadline-time.monotonic())))[0]:
                continue
            data, peer = sock.recvfrom(32769); packets += 1
            for item in parse(data, peer[0], selected['network'], message_id):
                found[(item['identity'], item['host'])] = item
                if len(found) >= 32:
                    return list(found.values())
    return sorted(found.values(), key=lambda d: ipaddress.ip_address(d['host']))
