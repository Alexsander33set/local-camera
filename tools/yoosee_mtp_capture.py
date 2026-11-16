#!/usr/bin/env python3
"""Inspect outgoing Yoosee talkback metadata in an owned classic PCAP.

Read-only, no audio export, session keys, IDs, or raw packets in the report.
Only complete unfragmented KCP PUSH messages in the observed MTP profile are
decoded. Missing session negotiation, fragments and unknown frames are counted.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'camera_local'))
from yoosee_protocol import decode_mode1, rc5_decrypt, rc5_schedule, sdk_id_key
from yoosee_gute_capture import udp_packets
from yoosee_mtp_protocol import segments


def kcp_chunks(raw):
    return [(s.conversation, s.command, s.fragment, s.sequence, s.payload)
            for s in segments(raw)]


def media_tlv(raw, key):
    if len(raw) < 4 or len(raw) > 65535 or raw[0] != 4 or struct.unpack_from('<H', raw, 2)[0] != len(raw):
        raise ValueError('Unsupported media TLV')
    if raw[1] != 2:
        raise ValueError('Unsupported media flags')
    if len(key) != 8:
        raise ValueError('Unsupported MTP session key')
    table = rc5_schedule(key)
    out = bytearray(raw[4:])
    for offset in range(0, len(out)//8*8, 8):
        out[offset:offset+8] = rc5_decrypt(out[offset:offset+8], table)
    return bytes(out)


def media_metadata(data):
    events = []
    while data:
        if len(data) < 28 or data[:4] != b'\xff\xff\xff\x88':
            raise ValueError('Unsupported media header')
        kind = data[5]
        if kind == 1:
            codec, option, mode, width, rate, samples = struct.unpack_from('<BBBBIH', data, 8)
            events.append({'event':'audio_format','codec_id':codec,'codec_name':{
                0:'PCM/NONE',1:'G711A',2:'G711U',3:'G726',4:'AAC',5:'AMR',6:'ADPCMA',7:'OPUS'}.get(codec,'unknown'),
                'codec_option':option,'channel_mode':mode,'bit_width_code':width,
                'announced_sample_rate':rate,'announced_samples_per_frame':samples})
            data = data[28:]
        elif kind == 3:
            length = struct.unpack_from('<H', data, 6)[0]
            if 28+length > len(data):raise ValueError('Truncated media message')
            body = data[28:28+length]
            if len(body) == 9 and body[:2] == b'\0\x32' and body[8] in (0,1):
                events.append({'event':'microphone','enabled':bool(body[8])})
            data = data[28+length:]
        elif kind == 0:
            count, video = struct.unpack_from('<HI', data, 6)
            if count > 256 or video or 28+count*2 > len(data):
                raise ValueError('Unsupported audio-only block')
            sizes = struct.unpack_from('<'+'H'*count, data, 28)
            length = 28+count*2+sum(sizes)
            if length > len(data):raise ValueError('Truncated audio block')
            pos = 28+count*2
            amr = 0
            for size in sizes:
                if size == 32 and data[pos] == 0x3c:amr += 1
                pos += size
            events.append({'event':'audio','frames':count,'bytes':sum(sizes),
                           'frame_sizes':dict(Counter(sizes)), 'amr_ft7_frames':amr})
            data = data[length:]
        else:
            raise ValueError('Unsupported media packet type')
    return events


def summarize(path, camera_ip, id_key):
    sessions, seen, events = {}, set(), []
    counts = Counter()
    for stamp, src, dst, sport, dport, raw in udp_packets(path):
        if dst != camera_ip:continue
        if raw[:2] == b'\x7e\xa4':
            try:
                calling = decode_mode1(raw,id_key)
                if len(calling) >= 128:
                    sessions[(src,sport,struct.unpack_from('<I',calling,28)[0])] = calling[120:128]
            except ValueError:counts['invalid_calling'] += 1
            continue
        if raw[:2] != b'\xc0\x10':continue
        try:chunks = kcp_chunks(raw)
        except ValueError:counts['invalid_mtp'] += 1;continue
        for conv, command, fragment, sequence, body in chunks:
            if command != 81:continue
            identity = (src,sport,conv,sequence)
            if identity in seen:counts['retransmissions'] += 1;continue
            if len(seen) >= 100000:raise ValueError('Capture exceeds analysis limit')
            seen.add(identity)
            if fragment:counts['fragmented_push'] += 1;continue
            if not body or body[0] != 4:counts['other_push'] += 1;continue
            key = sessions.get((src,sport,conv))
            if key is None:counts['missing_session'] += 1;continue
            try:parsed = media_metadata(media_tlv(body,key))
            except ValueError:counts['unsupported_media'] += 1;continue
            for event in parsed:
                counts[event['event']] += 1
                if event['event']=='audio':counts['audio_frames'] += event['frames']
                elif len(events)<1000:events.append(event)
    return {'counts':dict(counts),'events':events}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pcap',type=Path)
    parser.add_argument('--camera-ip',required=True)
    parser.add_argument('--sdk-dll',type=Path,required=True)
    args = parser.parse_args()
    print(json.dumps(summarize(args.pcap,args.camera_ip,sdk_id_key(args.sdk_dll)),indent=2))


if __name__ == '__main__':main()
