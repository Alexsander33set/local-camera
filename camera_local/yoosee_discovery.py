"""Bounded, credential-free Yoosee LAN discovery. See protocol evidence in docs."""
import ipaddress
import secrets
import socket
import struct
import time

def make_probe(sequence, reply_port):
    if not 0 <= sequence <= 0xffffffff or not 1 <= reply_port <= 65535:
        raise ValueError('Invalid sequence or reply port')
    packet = bytearray(28)
    struct.pack_into('<HH', packet, 0, 0x0270, 28)
    struct.pack_into('<I', packet, 12, sequence)
    packet[22:24] = b'\x01\x02'
    # Low three bits are an SDK client type, bit 3 is set by send_loop.
    # 0x0a is the combination tested against firmware 37.00.14.
    struct.pack_into('<HH', packet, 24, 0x0a, reply_port)
    return bytes(packet)


def parse_reply(packet, sender, network):
    """Parse only the observed response variant; do not guess unknown fields."""
    try:
        address = ipaddress.IPv4Address(sender)
        net = ipaddress.IPv4Network(network)
    except ValueError:
        return None
    if address not in net or address in (net.network_address, net.broadcast_address):
        return None
    if not 36 <= len(packet) <= 1024:
        return None
    message_type, size = struct.unpack_from('<HH', packet)
    # The tested camera does NOT echo the request sequence at offset 12 (or 16).
    # Reception window + selected subnet are scope checks, not authentication.
    if message_type != 0x0370 or size != len(packet):
        return None
    device_id = struct.unpack_from('<Q', packet, 28)[0]
    if not device_id:
        return None
    return {'host': sender, 'source': 'yoosee', 'identity': '',
            'yoosee_id': str(device_id), 'response_bytes': len(packet),
            'identity_authenticated': False}


def discover(selected, timeout=4):
    if not 1 <= timeout <= 10:
        raise ValueError('Timeout deve estar entre 1 e 10 segundos')
    net = ipaddress.IPv4Network(selected['network'])
    # Avoid broad network broadcasts on enterprise/VPN-sized networks.
    if net.prefixlen < 24 or net.prefixlen > 30:
        raise ValueError('Esta ferramenta experimental exige uma LAN /24 a /30')
    found = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind((selected['address'], 0))
        sock.settimeout(.2)
        deadline, next_send, sent, received = time.monotonic() + timeout, 0, 0, 0
        while time.monotonic() < deadline and received < 256:
            now = time.monotonic()
            if sent < 2 and now >= next_send:
                sequence = secrets.randbits(32)
                sock.sendto(make_probe(sequence, sock.getsockname()[1]),
                            (str(net.broadcast_address), 8899))
                sent += 1
                next_send = now + 1
            try:
                packet, peer = sock.recvfrom(1025)
            except socket.timeout:
                continue
            received += 1
            item = parse_reply(packet, peer[0], str(net))
            if item:
                found[(item['host'], item['yoosee_id'])] = item
    results = sorted(found.values(), key=lambda i: ipaddress.IPv4Address(i['host']))
    for item in results:
        item['duplicate_identity'] = sum(r['yoosee_id'] == item['yoosee_id'] for r in results) > 1
    return results
