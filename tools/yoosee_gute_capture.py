#!/usr/bin/env python3
"""Read-only analysis of a PCAPdroid RAW/IPv4 capture from an owned camera.

Decodes the observed GUTE mode 1, verifies its checksum, and emits only
allowlisted light fields and SD list counts. No sockets, credentials, media,
device/account IDs, filenames, raw JSON, or decrypted packet dumps in output.
Requires the exact user-provided PC SDK binary; never executes the DLL.
"""
import argparse
import collections
import ipaddress
import json
from pathlib import Path
import struct


import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'camera_local'))
from yoosee_protocol import (rc5_schedule, rc5_decrypt, sdk_id_key, decode_mode1)


def udp_packets(path):
    """Stream classic little-endian microsecond PCAP, DLT_RAW (101) only.

    IPv6, fragments, TCP, and other protocols are skipped, never guessed.
    """
    with Path(path).open('rb') as stream:
        header = stream.read(24)
        if len(header) != 24 or header[:4] != b'\xd4\xc3\xb2\xa1':
            raise ValueError('Expected little-endian microsecond PCAP')
        if struct.unpack_from('<HH', header, 4) != (2, 4) or struct.unpack_from('<I', header, 20)[0] != 101:
            raise ValueError('Expected PCAP 2.4 DLT_RAW (PCAPdroid without extensions)')
        while True:
            record = stream.read(16)
            if not record:
                return
            if len(record) != 16:
                raise ValueError('Truncated PCAP record')
            seconds, microseconds, size, original = struct.unpack('<IIII', record)
            if size > 65535 or size > original or microseconds >= 1000000:
                raise ValueError('Invalid PCAP record')
            packet = stream.read(size)
            if len(packet) != size:
                raise ValueError('Truncated PCAP packet')
            if len(packet) < 20 or packet[0] >> 4 != 4 or packet[9] != 17:
                continue
            ihl = (packet[0] & 15) * 4
            total = struct.unpack_from('!H', packet, 2)[0]
            fragment = struct.unpack_from('!H', packet, 6)[0]
            if fragment & 0x3fff:  # MF or nonzero fragment offset
                continue
            if ihl < 20 or ihl + 8 > total or total > len(packet):
                continue
            sport, dport, udp_length = struct.unpack_from('!HHH', packet, ihl)
            if udp_length < 8 or ihl + udp_length > total:
                continue
            yield (seconds + microseconds / 1e6, str(ipaddress.IPv4Address(packet[12:16])),
                   str(ipaddress.IPv4Address(packet[16:20])), sport, dport,
                   packet[ihl + 8:ihl + udp_length])


def message_summary(packet, outbound):
    if packet[1] != 0xb9 or len(packet) < 60:
        return None
    if struct.unpack_from('<H', packet, 48)[0] != len(packet) - 52:
        return None
    domain, command = packet[52:54]
    payload = packet[60:]
    if domain == 1:
        try:
            obj = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(obj, dict) or type(obj.get('type')) is not int or obj['type'] not in (11, 12, 20, 21):
            return None
        result = {'event': 'light', 'type': obj['type']}
        for name in ('err', 'errCode'):
            if type(obj.get(name)) is int:
                result[name] = obj[name]
        data = obj.get('data')
        if isinstance(data, dict):
            for name in ('whiteLightCtrl', 'whiteLightStatus', 'brightness'):
                if type(data.get(name)) is int:
                    result[name] = data[name]
        return result
    if domain != 0 or command not in (16, 18):
        return None
    if outbound and len(payload) == 43 and payload[0] == 2:
        return {'event': 'sd_request', 'command': command, 'version': 2,
                'page_size': struct.unpack_from('<I', payload, 17)[0],
                'page': struct.unpack_from('<I', payload, 21)[0]}
    if not outbound and len(payload) >= 26 and payload[0] == 2:
        package, page, pages, count, _base, type_count = struct.unpack_from('<IIIIQB', payload, 1)
        # V2: 26-byte header, type names in 17-byte slots, 9-byte entries.
        if 26 + type_count * 17 + count * 9 != len(payload):
            return None  # No partial reassembly or optimistic record counts.
        return {'event': 'sd_response', 'command': command, 'version': 2,
                'page': page, 'page_count': pages, 'count': count, 'type_count': type_count,
                'last_package': package == 0xffffffff}
    return None


def summarize(path, camera_ip, id_key):
    camera_ip = str(ipaddress.IPv4Address(camera_ip))
    report = {'camera_udp_packets': 0, 'mode1_valid': 0, 'mode1_invalid': 0, 'events': []}
    kinds = collections.Counter()
    start = None
    for stamp, src, dst, _sport, _dport, raw in udp_packets(path):
        if camera_ip not in (src, dst):
            continue
        if start is None:
            start = stamp
        report['camera_udp_packets'] += 1
        if len(raw) < 24 or raw[0] not in (0x7e, 0x7f) or raw[22] & 3 != 1:
            continue
        try:
            packet = decode_mode1(raw, id_key)
        except ValueError:
            report['mode1_invalid'] += 1
            continue
        report['mode1_valid'] += 1
        kinds[raw[:2].hex()] += 1
        event = message_summary(packet, dst == camera_ip)
        if event:
            event.update(seconds=round(stamp - start, 3), direction='out' if dst == camera_ip else 'in')
            if len(report['events']) >= 10000:
                raise ValueError('Event limit exceeded; analyze a shorter capture')
            report['events'].append(event)
    report['frame_types'] = dict(kinds)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pcap', type=Path)
    parser.add_argument('--camera-ip', required=True)
    parser.add_argument('--sdk-dll', required=True, type=Path)
    args = parser.parse_args()
    try:
        report = summarize(args.pcap, args.camera_ip, sdk_id_key(args.sdk_dll))
    except (ValueError, OSError) as exc:
        parser.exit(1, f'Capture analysis failed: {exc}\n')
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
