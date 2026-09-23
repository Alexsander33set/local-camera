"""Bounded, credential-free WS-Discovery on one explicitly selected LAN interface."""
import fcntl
import ipaddress
import select
import socket
import struct
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from catalog import identity

D = 'http://schemas.xmlsoap.org/ws/2005/04/discovery'
A = 'http://schemas.xmlsoap.org/ws/2004/08/addressing'
S = 'http://www.w3.org/2003/05/soap-envelope'
PRIVATE = tuple(ipaddress.ip_network(x) for x in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))


def interfaces():
    result = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for _, name in socket.if_nameindex():
            try:
                request = struct.pack('256s', name.encode()[:15])
                flags = struct.unpack('H', fcntl.ioctl(sock, 0x8913, request)[16:18])[0]
                if not flags & 1 or not flags & 0x1000 or flags & 8:  # up, multicast, not loopback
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
                result.append({'host': sender, 'onvif_port': port, 'identity': epr,
                               'device_path': url.path})
                break
        return result
    except (ET.ParseError, ValueError, TypeError):
        return []


def discover(interface_name, timeout=4):
    selected = next((i for i in interfaces() if i['name'] == interface_name), None)
    if selected is None:
        raise ValueError('Rede indisponível. Escolha uma interface local ativa.')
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
