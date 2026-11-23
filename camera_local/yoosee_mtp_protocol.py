"""Observed LAN MTP framing. This is not a complete KCP implementation."""
from dataclasses import dataclass
import struct


@dataclass(frozen=True)
class Segment:
    conversation: int
    command: int
    fragment: int
    window: int
    timestamp: int
    sequence: int
    unacknowledged: int
    payload: bytes


def _checksum(raw):
    check = struct.unpack_from('<H', raw, 2)[0]
    for n, offset in enumerate(range(6, 30, 2)):
        value = struct.unpack_from('<H', raw, offset)[0]
        check ^= ((value << n) | (value >> (16 - n))) & 0xffff
    return check


def unwrap(raw, control=False):
    if len(raw) < 30 or len(raw) > 2047 or raw[:2] != bytes((0xc0, 0x90 if control else 0x10)):
        raise ValueError('Unsupported MTP frame')
    if ((raw[3] << 3) | (raw[2] & 7)) != len(raw):
        raise ValueError('MTP length mismatch')
    if _checksum(raw) != struct.unpack_from('<H', raw, 4)[0]:
        raise ValueError('MTP checksum mismatch')
    return raw[6:]


def wrap(payload, control=False):
    if not 24 <= len(payload) <= 2041:
        raise ValueError('Unsupported MTP payload size')
    raw = bytearray(bytes((0xc0, 0x90 if control else 0x10)) + bytes(4) + payload)
    raw[2], raw[3] = len(raw) & 7, len(raw) >> 3
    struct.pack_into('<H', raw, 4, _checksum(raw))
    return bytes(raw)


def segments(raw):
    data = unwrap(raw)
    pos, result = 0, []
    while pos + 24 <= len(data):
        fields = struct.unpack_from('<IBBHIIII', data, pos)
        pos += 24
        conv, command, fragment, window, stamp, sequence, una, length = fields
        if command not in (81, 82, 83, 84) or length > len(data) - pos:
            raise ValueError('Invalid KCP segment')
        if command != 81 and (fragment or length):
            raise ValueError('Invalid KCP control segment')
        result.append(Segment(conv, command, fragment, window, stamp, sequence, una, data[pos:pos + length]))
        pos += length
    if pos != len(data):
        raise ValueError('Truncated KCP segment')
    return result


def segment(conversation, command, sequence, timestamp, unacknowledged, payload=b''):
    if command not in (81, 82, 83, 84) or (command != 81 and payload):
        raise ValueError('Invalid KCP command')
    return wrap(struct.pack('<IBBHIIII', conversation, command, 0, 128,
                            timestamp & 0xffffffff, sequence, unacknowledged, len(payload)) + payload)


def stream_control(stream, operation):
    if operation not in (1, 4, 6):
        raise ValueError('Unsupported stream operation')
    raw = bytearray(76)
    raw[0] = 3
    struct.pack_into('<HII', raw, 2, len(raw), stream, operation)
    raw[64] = 9
    if operation == 1:
        raw[1] = 2
        struct.pack_into('<III', raw, 16, 1, 1, 2)
        raw[47] = 0x12
    return bytes(raw)


def stream_reply(raw, stream):
    # Android emits 76 bytes; this camera returns 80. No other profile is inferred.
    if (len(raw) not in (76, 80) or raw[:2] != b'\x03\0'
            or struct.unpack_from('<H', raw, 2)[0] != len(raw)
            or struct.unpack_from('<I', raw, 4)[0] != stream):
        return None
    op, result = struct.unpack_from('<II', raw, 8)
    return (op, result) if op in (2, 3, 4, 6) else None


def meter_ack(raw, link, client, device):
    unwrap(raw, control=True)
    if (len(raw) not in (74, 78) or raw[6:10] != b'\0\x01\x44\0'
            or struct.unpack_from('<I', raw, 10)[0] != link
            or struct.unpack_from('<QQ', raw, 18) != (device, client)):
        return None
    ack = bytearray(74)
    ack[7] = 2
    struct.pack_into('<H', ack, 8, 68)
    ack[10:14] = raw[10:14]
    ack[18:26], ack[26:34] = raw[26:34], raw[18:26]
    ack[34:46] = raw[34:46]
    ack[54:58] = raw[54:58]
    struct.pack_into('<I', ack, 58, 68)
    ack[70] = 4
    return wrap(ack[6:], control=True)


class ReceiveWindow:
    """Bounded KCP receive ordering; discard media, retain short control messages.

    This probe advertises 128 slots, does not reassemble media, and never claims
    support for continuous streaming, loss recovery of audio, or congestion control.
    """
    def __init__(self):
        self.next = 0
        self.pending = {}

    def push(self, item):
        sn = item.sequence
        if sn >= self.next + 128:
            return False, []
        if sn < self.next or sn in self.pending:
            return True, []
        body = item.payload
        self.pending[sn] = body if not item.fragment and len(body) in (76, 80) and body[:1] == b'\x03' else None
        delivered = []
        while self.next in self.pending:
            message = self.pending.pop(self.next)
            if message is not None:
                delivered.append(message)
            self.next += 1
        return True, delivered
