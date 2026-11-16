"""Observed Yoosee GUTE mode 1 codec; no network access or bundled SDK binaries."""
import base64
import hashlib
from pathlib import Path
import struct


SDK_SHA256 = 'ec07cb4b98bc486e8bdb058c8695d16f0fb2c524be50dd8c9d0f0cfa87fa0990'
MASK = 0xffffffff


def rol(value, count):
    count &= 31
    value &= MASK
    return ((value << count) | (value >> (32 - count))) & MASK


def rc5_schedule(key, rounds=6):
    if not 1 <= len(key) <= 255 or not 0 <= rounds <= 255:
        raise ValueError('Invalid RC5 parameters')
    padded = key + bytes((-len(key)) % 4)
    words = list(struct.unpack('<' + 'I' * (len(padded) // 4), padded))
    table = [(0xb7e15163 + i * 0x9e3779b9) & MASK for i in range(2 * (rounds + 1))]
    a = b = i = j = 0
    for _ in range(3 * max(len(table), len(words))):
        a = table[i] = rol(table[i] + a + b, 3)
        b = words[j] = rol(words[j] + a + b, a + b)
        i = (i + 1) % len(table)
        j = (j + 1) % len(words)
    return table


def rc5_decrypt(block, table):
    if len(block) != 8:
        raise ValueError('Invalid RC5 block')
    a, b = struct.unpack('<II', block)
    for i in range(len(table) // 2 - 1, 0, -1):
        b = rol(b - table[2 * i + 1], -a) ^ a
        a = rol(a - table[2 * i], -b) ^ b
    return struct.pack('<II', (a - table[0]) & MASK, (b - table[1]) & MASK)


def sdk_id_key(path):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != SDK_SHA256:
        raise ValueError('Unsupported IOT_LIB.dll; offsets are version-specific')
    pe = struct.unpack_from('<I', data, 60)[0]
    section_table = pe + 24 + struct.unpack_from('<H', data, pe + 20)[0]
    for i in range(struct.unpack_from('<H', data, pe + 6)[0]):
        _, size, address, _, offset = struct.unpack_from('<8sIIII', data, section_table + i * 40)
        if address <= 0x215320 < address + size:
            start = offset + 0x215320 - address
            key = base64.b64decode(data[start:start + 16], validate=True)
            if len(key) == 12:
                return key
    raise ValueError('SDK constant unavailable')


def crypt_length(packet):
    length = len(packet) - 24
    if packet[22] & 64:
        length -= 80
    if packet[23] & 1:
        length -= 16
    if length < 0:
        raise ValueError('Invalid protected length')
    return length


def checksum(packet):
    length = crypt_length(packet)
    value = struct.unpack_from('<I', packet, 20)[0] & 0xffffff
    for offset in [0, 4, 8, 12] + list(range(24, 24 + (length // 4) * 4, 4)):
        value ^= struct.unpack_from('<I', packet, offset)[0]
    return value


def decode_mode1(raw, id_key):
    if (len(raw) < 24 or len(raw) > 65535 or raw[0] not in (0x7e, 0x7f)
            or struct.unpack_from('<H', raw, 2)[0] != len(raw) or raw[22] & 3 != 1):
        raise ValueError('Unsupported GUTE frame')
    length = crypt_length(raw)
    table = rc5_schedule(raw[:4] + raw[20:23] + b'\0')
    packet = bytearray(raw)
    packet[4:12] = rc5_decrypt(bytes(a ^ b for a, b in zip(raw[4:12], raw[12:20])), rc5_schedule(id_key))
    packet[12:20] = rc5_decrypt(raw[12:20], table)
    for offset in range(24, 24 + (length // 8) * 8, 8):
        packet[offset:offset + 8] = rc5_decrypt(raw[offset:offset + 8], table)
    if checksum(packet) != struct.unpack_from('<I', packet, 16)[0]:
        raise ValueError('GUTE checksum mismatch')
    # This XOR checksum is not authentication and omits the final partial word.
    return bytes(packet)


def rc5_encrypt(block, table):
    a, b = struct.unpack('<II', block)
    a, b = (a + table[0]) & MASK, (b + table[1]) & MASK
    for i in range(1, len(table) // 2):
        a = (rol(a ^ b, b) + table[2 * i]) & MASK
        b = (rol(b ^ a, a) + table[2 * i + 1]) & MASK
    return struct.pack('<II', a, b)


def encode_mode1(plain, id_key):
    if (len(plain) < 24 or len(plain) > 65535 or plain[0] not in (0x7e, 0x7f)
            or struct.unpack_from('<H', plain, 2)[0] != len(plain) or plain[22] & 3 != 1):
        raise ValueError('Unsupported GUTE frame')
    length = crypt_length(plain)
    packet = bytearray(plain)
    struct.pack_into('<I', packet, 16, checksum(packet))
    table = rc5_schedule(plain[:4] + plain[20:23] + b'\0')
    packet[12:20] = rc5_encrypt(packet[12:20], table)
    for offset in range(24, 24 + (length // 8) * 8, 8):
        packet[offset:offset + 8] = rc5_encrypt(packet[offset:offset + 8], table)
    identity = rc5_encrypt(plain[4:12], rc5_schedule(id_key))
    packet[4:12] = bytes(a ^ b for a, b in zip(identity, packet[12:20]))
    return bytes(packet)


def acknowledgement(packet, id_key):
    if len(packet) < 24 or packet[22] & 3 != 1 or packet[23] & 1:
        raise ValueError('Unsupported ACK profile')
    ack = bytearray(32)
    ack[:2] = packet[:2]
    struct.pack_into('<H', ack, 2, len(ack))
    ack[4:16] = packet[4:16]
    ack[22:24] = b'\x11\x02'
    struct.pack_into('<H', ack, 24, 4)
    return encode_mode1(ack, id_key)
