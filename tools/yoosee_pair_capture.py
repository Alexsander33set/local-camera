#!/usr/bin/env python3
"""Import an owned Yoosee capture into a private local spotlight pairing file.

No account IDs or codec material are printed. This is an explicit research
pairing step, not automatic trust of a LAN announcement.
"""
import argparse
import json
import os
from pathlib import Path
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'camera_local'))
from yoosee_protocol import decode_mode1, sdk_id_key
from yoosee_gute_capture import udp_packets


def extract(path, camera_ip, device_id, key):
    candidates = set()
    for _stamp, _src, dst, _sport, _dport, raw in udp_packets(path):
        if dst != camera_ip:
            continue
        try:
            packet = decode_mode1(raw, key)
        except ValueError:
            continue
        if (len(packet) < 60 or packet[1] != 0xb9 or packet[52:54] != b'\x01\xff'
                or struct.unpack_from('<Q', packet, 28)[0] != int(device_id)
                or packet[60:] != b'{"type":12}'):
            continue
        candidates.add((struct.unpack_from('<Q', packet, 36)[0], struct.unpack_from('<Q', packet, 4)[0]))
    if len(candidates) != 1:
        raise ValueError('A captura precisa conter uma única identidade de cliente consultando esta câmera.')
    client, transport = candidates.pop()
    return {'client_id': str(client), 'transport_id': str(transport), 'id_key': key.hex()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pcap', type=Path)
    parser.add_argument('--camera-ip', required=True)
    parser.add_argument('--device-id', required=True)
    parser.add_argument('--sdk-dll', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not args.device_id.isdecimal() or not 0 < int(args.device_id) < 2**64:
        parser.error('ID Yoosee inválido')
    profile = extract(args.pcap, args.camera_ip, args.device_id, sdk_id_key(args.sdk_dll))
    document = {'version': 1, 'devices': {}}
    if args.output.exists():
        document = json.loads(args.output.read_text())
        if document.get('version') != 1 or not isinstance(document.get('devices'), dict):
            parser.error('Arquivo de vínculos incompatível; não foi sobrescrito')
    document['devices'][args.device_id] = profile
    args.output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix='.yoosee-pairing-', dir=args.output.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(document, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, args.output)
    finally:
        Path(temporary).unlink(missing_ok=True)
    print('Vínculo local salvo com permissões privadas. Consulte o estado para validar o acesso.')


if __name__ == '__main__':
    main()
