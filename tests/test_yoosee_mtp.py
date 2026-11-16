import json
from pathlib import Path
import socket
import struct
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import yoosee_mtp_capture as capture
import yoosee_mtp_probe as probe
from yoosee_mtp_protocol import (ReceiveWindow, Segment, meter_ack, segment, segments,
                                  stream_control, stream_reply, unwrap, wrap)
from yoosee_protocol import decode_mode1, encode_mode1, rc5_encrypt, rc5_schedule

PROFILE = {'client_id': 123, 'transport_id': 456, 'id_key': b'123456789abc'}


def media(kind):
    out = bytearray(28)
    out[:4] = b'\xff\xff\xff\x88'
    out[5] = kind
    return out


def encrypt_media(body, key=b'12345678'):
    raw = bytearray(body)
    table = rc5_schedule(key)
    for offset in range(0, len(raw) // 8 * 8, 8):
        raw[offset:offset + 8] = rc5_encrypt(raw[offset:offset + 8], table)
    return b'\x04\x02' + struct.pack('<H', len(raw) + 4) + raw


def meter(link=42, device=789, client=123):
    raw = bytearray(74)
    raw[7] = 1
    struct.pack_into('<HI', raw, 8, 68, link)
    struct.pack_into('<QQIQ', raw, 18, device, client, 7, 123456)
    struct.pack_into('<II', raw, 54, 3, 68)
    return wrap(raw[6:], control=True)


class MtpTests(unittest.TestCase):
    def test_envelope_rejects_corruption_and_chunk_overflow(self):
        raw = segment(42, 81, 0, 1234, 0, b'private')
        item = segments(raw)[0]
        self.assertEqual((item.conversation, item.timestamp, item.payload), (42, 1234, b'private'))
        corrupted = bytearray(raw); corrupted[8] ^= 1
        bad_length = bytearray(unwrap(raw)); struct.pack_into('<I', bad_length, 20, 999)
        control_data = struct.pack('<IBBHIIII', 42, 82, 0, 128, 0, 0, 0, 1) + b'x'
        for bad in (raw[:-1], raw + b'x', bytes(corrupted), wrap(bad_length), wrap(control_data), wrap(unwrap(raw) + b'x')):
            with self.assertRaises(ValueError): segments(bad)
        with self.assertRaises(ValueError): wrap(bytes(2042))
        # Multiple ACKs share one MTP envelope.
        self.assertEqual(len(segments(wrap(unwrap(segment(42, 82, 1, 0, 2)) * 3))), 3)

    def test_meter_ack_is_scoped_and_does_not_echo_unknown_bytes(self):
        raw = meter()
        result = meter_ack(raw, 42, 123, 789)
        unwrap(result, control=True)
        self.assertEqual(result[7], 2)
        self.assertEqual(struct.unpack_from('<QQ', result, 18), (123, 789))
        self.assertEqual(result[34:46], raw[34:46])
        self.assertEqual(result[46:54], bytes(8))
        self.assertIsNone(meter_ack(raw, 43, 123, 789))
        self.assertIsNone(meter_ack(raw, 42, 999, 789))
        self.assertIsNone(meter_ack(result, 42, 789, 123))

    def test_new_call_contains_fresh_fields_and_no_reference_capture(self):
        raw = decode_mode1(probe.calling(PROFILE, 789, '192.168.50.10', 42, 84, b'12345678', 91), PROFILE['id_key'])
        self.assertEqual(len(raw), 177)
        self.assertEqual(struct.unpack_from('<IQQ', raw, 28), (42, 123, 789))
        self.assertEqual(raw[120:128], b'12345678')
        self.assertEqual(struct.unpack_from('<III', raw, 132), (84, 1, 1))
        self.assertEqual(raw[52:64], bytes(12))
        self.assertEqual(raw[20:22], bytes(2))
        self.assertEqual(raw[64:68], socket.inet_aton('192.168.50.10'))

    def test_ordering_duplicate_and_far_future_do_not_grow_window(self):
        window = ReceiveWindow()
        def item(sn):
            return Segment(42, 81, 0, 128, 0, sn, 0, stream_control(84, 4))
        self.assertEqual(window.push(item(1)), (True, []))
        self.assertEqual(window.push(item(1)), (True, []))
        self.assertEqual(window.push(item(100000)), (False, []))
        accepted, messages = window.push(item(0))
        self.assertTrue(accepted); self.assertEqual(len(messages), 2)
        self.assertEqual(window.next, 2); self.assertFalse(window.pending)
        self.assertEqual(window.push(item(0)), (True, []))

    def test_stream_reply_requires_matching_stream_length_and_flags(self):
        raw = bytearray(stream_control(84, 4))
        struct.pack_into('<I', raw, 8, 2)
        self.assertEqual(stream_reply(raw, 84), (2, 0))
        self.assertIsNone(stream_reply(raw, 999))
        self.assertIsNone(stream_reply(raw + b'x', 84))
        raw[1] = 2
        self.assertIsNone(stream_reply(raw, 84))

    def test_probe_accepts_only_correlated_session_and_closes(self):
        client = Mock(profile=PROFILE, device_id=789, peer=('192.168.50.20', 44879))
        client.sock.getsockname.return_value = ('192.168.50.10', 30000)
        state = probe.Probe(client)
        response = bytearray(stream_control(state.stream, 4)); struct.pack_into('<I', response, 8, 2)
        client.sock.recvfrom.return_value = (segment(state.command ^ 7, 81, 0, 1234, 0, response), client.peer)
        state.receive(); self.assertFalse(state.result['accepted'])
        client.sock.recvfrom.return_value = (segment(state.command, 81, 0, 1234, 0, response), ('192.168.50.21', 44879))
        state.receive(); self.assertFalse(state.result['accepted'])
        client.sock.recvfrom.return_value = (segment(state.command, 81, 0, 1234, 0, response), client.peer)
        state.receive(); self.assertTrue(state.result['accepted'])
        client.sock.recvfrom.return_value = (segment(state.command, 82, 1, 1234, 1), client.peer)
        state.close(); self.assertTrue(state.result['close_acknowledged'])
        last = segments(client.sock.sendto.call_args.args[0])[0]
        self.assertEqual(struct.unpack_from('<I', last.payload, 8)[0], 4)
        before = client.sock.sendto.call_count
        state.close(); self.assertEqual(client.sock.sendto.call_count, before)
        for secret in ('12345678', 'client_id', 'transport_id', 'id_key'):
            self.assertNotIn(secret, json.dumps(state.result))

    def test_probe_cleanup_runs_even_on_exception_and_reception_is_bounded(self):
        client = Mock(profile=PROFILE, device_id=789, peer=('192.168.50.20', 44879))
        client.sock.getsockname.return_value = ('192.168.50.10', 30000)
        state = probe.Probe(client)
        with patch.object(state, 'receive', side_effect=OSError), patch.object(state, 'close') as close:
            with self.assertRaises(OSError): state.run()
            close.assert_called_once()
        state.result['received_packets'] = state.MAX_PACKETS
        client.sock.recvfrom.return_value = (b'noise', ('192.168.50.21', 1))
        with self.assertRaisesRegex(ValueError, 'Limite'): state.receive()

    def test_media_metadata_has_no_audio_payload_or_session_key(self):
        header = media(1)
        struct.pack_into('<BBBBIH', header, 8, 5, 0, 0, 1, 16000, 160)
        microphone = media(3); struct.pack_into('<H', microphone, 6, 9)
        microphone += b'\0\x32\0\0' + bytes(4) + b'\x01'
        audio = media(0); struct.pack_into('<H', audio, 6, 1)
        audio += struct.pack('<H', 32) + b'\x3c' + b'PRIVATE_VOICE'.ljust(31, b'x')
        key = b'12345678'
        decrypted = capture.media_tlv(encrypt_media(header + microphone + audio, key), key)
        events = capture.media_metadata(decrypted)
        self.assertEqual([e['event'] for e in events], ['audio_format', 'microphone', 'audio'])
        self.assertEqual(events[0]['announced_sample_rate'], 16000)
        self.assertTrue(events[1]['enabled'])
        self.assertEqual(events[2]['amr_ft7_frames'], 1)
        self.assertNotIn('PRIVATE_VOICE', json.dumps(events))
        self.assertNotIn(key.decode(), json.dumps(events))
        for broken in (audio[:-1], header[:20], bytes(28)):
            with self.assertRaises(ValueError): capture.media_metadata(broken)
        with self.assertRaises(ValueError): capture.media_tlv(encrypt_media(header), b'short')

    def test_capture_deduplicates_per_channel_and_requires_calling(self):
        key, link = b'12345678', 42
        call = probe.calling(PROFILE, 789, '192.168.50.10', link, 84, key, 91)
        header = media(1); struct.pack_into('<BBBBIH', header, 8, 5, 0, 0, 1, 16000, 160)
        audio = media(0); struct.pack_into('<H', audio, 6, 1)
        audio += struct.pack('<H', 32) + b'\x3c' + bytes(31)
        frames = [call, segment(link ^ 0x80000000, 81, 0, 0, 0, stream_control(84, 1)),
                  segment(link, 81, 0, 0, 0, encrypt_media(header)),
                  segment(link, 81, 1, 0, 0, encrypt_media(audio))]
        frames.append(frames[-1])
        packets = [(1, '192.168.50.10', '192.168.50.20', 40000, 44879, raw) for raw in frames]
        with patch.object(capture, 'udp_packets', return_value=packets):
            result = capture.summarize(None, '192.168.50.20', PROFILE['id_key'])
        self.assertEqual(result['counts']['audio_frames'], 1)
        self.assertEqual(result['counts']['retransmissions'], 1)
        self.assertEqual(result['counts']['audio_format'], 1)
        with patch.object(capture, 'udp_packets', return_value=packets[1:]):
            result = capture.summarize(None, '192.168.50.20', PROFILE['id_key'])
        self.assertNotIn('audio', result['counts'])
        self.assertEqual(result['counts']['missing_session'], 2)


if __name__ == '__main__':
    unittest.main()
