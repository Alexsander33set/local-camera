"""Protocol validation uses a synthetic response, never a real device ID."""
import importlib.util
from pathlib import Path
import struct
import unittest

spec = importlib.util.spec_from_file_location('yoosee_lan_probe', Path(__file__).resolve().parents[1] / 'tools/yoosee_lan_probe.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ProbeTests(unittest.TestCase):
    def response(self):
        packet = bytearray(102)
        struct.pack_into('<HH', packet, 0, 0x0370, 102)
        struct.pack_into('<I', packet, 12, 0x12345678)
        struct.pack_into('<Q', packet, 28, 0x100000001)
        return packet

    def parse(self, packet, host='192.168.1.2'):
        return probe.parse_reply(packet, host, '192.168.1.0/24')

    def test_packet_layout(self):
        self.assertEqual(probe.make_probe(0x12345678, 8900).hex(),
                         '70021c0000000000000000007856341200000000000001020a00c422')

    def test_64_bit_id_and_untrusted_status(self):
        item = self.parse(self.response())
        self.assertEqual(item['yoosee_id'], '4294967297')
        self.assertFalse(item['identity_authenticated'])

    def test_response_does_not_echo_request_sequence(self):
        packet = self.response()
        struct.pack_into('<I', packet, 12, 0xabcdef12)
        self.assertIsNotNone(self.parse(packet))

    def test_wrong_network_length_or_type(self):
        packet = self.response()
        for host in ['192.168.2.2', '192.168.1.255', '192.168.1.0', '127.0.0.1', 'invalid']:
            self.assertIsNone(self.parse(packet, host))
        for length in [0, 2, 27, 35, 101]:
            self.assertIsNone(self.parse(packet[:length]))
        self.assertIsNone(self.parse(packet + b'\x00'))
        packet[1] = 2
        self.assertIsNone(self.parse(packet))

    def test_empty_id_is_rejected(self):
        packet = self.response()
        packet[28:36] = b'\x00' * 8
        self.assertIsNone(self.parse(packet))


if __name__ == '__main__':
    unittest.main()
