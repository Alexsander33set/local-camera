import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('gute', Path(__file__).resolve().parents[1] / 'tools/yoosee_gute_capture.py')
gute = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gute)

# Synthetic IDs/data, generated independently from the disassembled encoder.
# No camera capture, account information, or vendor constant is embedded here.
FRAME = bytes.fromhex(
    '7eb97f001116c438ac9b8dbdcd8a30b75936519000000502511f1f7bac880e17'
    '511f1f7bac880e17511f1f7bac880e175169d248574db7b5e09b62f16199108f'
    '831ec7160145cb412fdaec36709f4c9efd1f9bbbacf6a23c422019bfd70741db'
    'd9c418282b83285d2faca48cd5a7ec5b4ab30465065713ff5854555245227d')
KEY = b'123456789abc'


def pcap(raw, source=b'\xc0\xa8\x32\x14', fragment=0):
    ip = bytearray(28)
    ip[0] = 0x45
    struct.pack_into('!HH', ip, 2, len(ip) + len(raw), 0)
    struct.pack_into('!H', ip, 6, fragment)
    ip[9] = 17
    ip[12:16] = source
    ip[16:20] = b'\x0a\x00\x00\x01'
    struct.pack_into('!HHHH', ip, 20, 40000, 40001, 8 + len(raw), 0)
    packet = bytes(ip) + raw
    return (bytes.fromhex('d4c3b2a1') + struct.pack('<HHIIII', 2, 4, 0, 0, 65535, 101)
            + struct.pack('<IIII', 123, 456, len(packet), len(packet)) + packet)


class GuteCaptureTests(unittest.TestCase):
    def test_independent_rfc2040_vectors(self):
        # RFC 2040 section 9.3; first CBC block with zero IV is raw RC5.
        for rounds, key, encrypted, plain in (
            (0, '00', '7a7bba4d79111d1e', '0000000000000000'),
            (1, '11', '2f759fe7ad86a378', '0000000000000000'),
            (8, '00', 'dcfe098577eca5ff', '0000000000000000'),
            # The reference CBC plaintext XOR IV is 1122334455667788.
            (12, '00', 'b2b3209db6594da4', '1122334455667788'),
        ):
            table = gute.rc5_schedule(bytes.fromhex(key), rounds)
            self.assertEqual(gute.rc5_decrypt(bytes.fromhex(encrypted), table).hex(), plain)

    def test_mode1_fixture_and_redacted_output(self):
        decoded = gute.decode_mode1(FRAME, KEY)
        self.assertIn(b'PRIVATE_FIXTURE', decoded)
        self.assertEqual(gute.message_summary(decoded, False),
                         {'event': 'light', 'type': 12, 'whiteLightStatus': 1})

    def test_rejects_corruption_wrong_key_and_bad_framing(self):
        corrupt = bytearray(FRAME)
        corrupt[24] ^= 1
        for raw in (b'', FRAME[:20], FRAME[:-1], bytes(corrupt), FRAME + b'x'):
            with self.assertRaises(ValueError):
                gute.decode_mode1(raw, KEY)
        with self.assertRaises(ValueError):
            gute.decode_mode1(FRAME, b'differentkey')

    def test_pcap_filters_destination_and_emits_only_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'capture.pcap'
            path.write_bytes(pcap(FRAME))
            result = gute.summarize(path, '192.168.50.20', KEY)
            self.assertEqual(result['mode1_valid'], 1)
            self.assertNotIn('PRIVATE_FIXTURE', json.dumps(result))
            self.assertNotIn('token', json.dumps(result))
            self.assertEqual(gute.summarize(path, '192.168.50.21', KEY)['mode1_valid'], 0)
            path.write_bytes(pcap(FRAME, fragment=0x2000))
            self.assertEqual(list(gute.udp_packets(path)), [])

    def test_pcap_rejects_truncation_and_unsupported_linktype(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'capture.pcap'
            bad_type = bytearray(pcap(FRAME))
            struct.pack_into('<I', bad_type, 20, 1)
            for data in (b'', pcap(FRAME)[:-1], pcap(FRAME) + b'x', bytes(bad_type)):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    list(gute.udp_packets(path))

    def test_sd_v2_counts_require_complete_payload(self):
        payload = struct.pack('<BIIIIQB', 2, 0xffffffff, 1, 2, 2, 0, 1)
        payload += b'allday' + bytes(11) + struct.pack('<IIBIIB', 0, 10, 0, 10, 10, 0)
        packet = bytearray(60)
        packet[1] = 0xb9
        packet[52:54] = b'\0\x10'
        struct.pack_into('<H', packet, 48, 8 + len(payload))
        packet.extend(payload)
        result = gute.message_summary(packet, False)
        self.assertEqual(result['count'], 2)
        self.assertEqual(result['page_count'], 2)
        self.assertTrue(result['last_package'])
        packet.pop()
        struct.pack_into('<H', packet, 48, len(packet) - 52)
        self.assertIsNone(gute.message_summary(packet, False))

    def test_unknown_sdk_is_rejected_before_constant_extraction(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'IOT_LIB.dll'
            path.write_bytes(b'not the verified SDK')
            with self.assertRaisesRegex(ValueError, 'Unsupported'):
                gute.sdk_id_key(path)


if __name__ == '__main__':
    unittest.main()
