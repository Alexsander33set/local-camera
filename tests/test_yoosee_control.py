import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_core import config
from manager import Manager
from settings import write
from yoosee_control import Client, load_pairings
from yoosee_protocol import acknowledgement, decode_mode1, encode_mode1
from test_yoosee_gute_capture import FRAME, KEY

PROFILE = {'client_id': 123, 'transport_id': 456, 'id_key': KEY}
CAMERA = {'host': '192.168.50.20', 'yoosee_id': '789'}
NETWORK = {'address':'192.168.50.10', 'network':'192.168.50.0/24'}


class ControlTests(unittest.TestCase):
    def test_encoder_matches_independent_fixture_and_ack(self):
        plain = decode_mode1(FRAME, KEY)
        self.assertEqual(encode_mode1(plain, KEY), FRAME)
        ack = decode_mode1(acknowledgement(plain, KEY), KEY)
        self.assertEqual(len(ack), 32)
        self.assertEqual(ack[4:16], plain[4:16])
        self.assertEqual(ack[22:], b'\x11\x02\x04\0' + bytes(6))

    def test_discovers_control_port_and_rejects_identity_mismatch(self):
        reply = bytearray(102)
        struct.pack_into('<HH', reply, 0, 0x370, 102)
        struct.pack_into('<Q', reply, 28, 789)
        struct.pack_into('<H', reply, 44, 44879)
        sock = Mock()
        sock.getsockname.return_value = (NETWORK['address'], 30000)
        sock.recvfrom.return_value = (bytes(reply), (CAMERA['host'], 44193))
        with patch('yoosee_control.interfaces', return_value=[NETWORK]), patch('yoosee_control.socket.socket', return_value=sock):
            with Client(CAMERA, PROFILE) as client:
                self.assertEqual(client.peer, (CAMERA['host'], 44879))
            sock.close.assert_called_once()
            struct.pack_into('<Q', reply, 28, 999)
            sock.recvfrom.return_value = (bytes(reply), (CAMERA['host'], 44193))
            sock.reset_mock()
            with self.assertRaisesRegex(ValueError, 'outra câmera'):
                with Client(CAMERA, PROFILE): pass
            self.assertEqual(sock.sendto.call_count, 1)  # Discovery only, no command.
            sock.close.assert_called_once()

    def test_request_ignores_unrelated_reply_and_acknowledges_correlated_reply(self):
        sock = Mock()
        client = Client(CAMERA, PROFILE)
        client.sock, client.peer = sock, (CAMERA['host'], 44879)
        def response(stamp):
            payload = b'\x01\0\0\0' + struct.pack('<I', stamp) + b'{"type":12,"data":{"whiteLightStatus":1}}'
            p = bytearray(52 + len(payload));p[:2] = b'\x7e\xb9'
            struct.pack_into('<H', p, 2, len(p));p[22:24] = b'\x05\x02'
            struct.pack_into('<IQQIH', p, 24, 2, PROFILE['client_id'], 789, 1, len(payload))
            p[52:] = payload
            return encode_mode1(p, KEY)
        sock.recvfrom.side_effect = [(b'bad', client.peer), (response(999), client.peer), (response(42), client.peer)]
        with patch('yoosee_control.secrets.randbits', return_value=42):
            self.assertTrue(client.light_status())
        self.assertEqual(sock.sendto.call_count, 3)  # Request plus two ACKs.
        request = decode_mode1(sock.sendto.call_args_list[0].args[0], KEY)
        self.assertEqual(request[20:22], bytes(2))  # Must never set compression accidentally.

    def test_write_requires_explicit_success_and_readback(self):
        client = Client(CAMERA, PROFILE)
        for result in ({'type':11}, {'err':True}, {'err':1}):
            with patch.object(client,'request',return_value=result):
                with self.assertRaisesRegex(ValueError,'recusou'):client.set_light(True)
        with patch.object(client,'request',side_effect=[{'err':0},{'data':{'whiteLightStatus':0}}]):
            with self.assertRaisesRegex(ValueError,'ainda não confirmou'):client.set_light(True)
        with patch.object(client,'request',side_effect=[{'errCode':0},{'data':{'whiteLightStatus':1}}]):
            self.assertTrue(client.set_light(True))
        with patch.object(client,'request',return_value={'data':{'whiteLightStatus':True}}):
            with self.assertRaises(ValueError):client.light_status()

    def test_private_pairing_public_catalog_and_lock_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'settings.json';write(path, config())
            manager = Manager(path, apply=lambda:None)
            manager.config['cameras'][0]['yoosee_id'] = '789'
            pairings = path.parent/'yoosee-pairings.json'
            pairings.write_text(json.dumps({'version':1,'devices':{'789':{
                'client_id':'123','transport_id':'456','id_key':KEY.hex()}}}))
            self.assertEqual(load_pairings(pairings)['789'], PROFILE)
            with patch('manager.discovery.interfaces',return_value=[]):
                public = manager.view()
            self.assertTrue(public['cameras'][0]['spotlight_paired'])
            for secret in ('client_id','transport_id','id_key',KEY.hex()):
                self.assertNotIn(secret,json.dumps(public))
            with patch('manager.YooseeClient') as factory:
                factory.return_value.__enter__.return_value.light_status.return_value = False
                self.assertFalse(manager.spotlight({'id':'camera','action':'status'})['enabled'])
                factory.return_value.__enter__.side_effect = ValueError('fixture')
                with self.assertRaises(ValueError):manager.spotlight({'id':'camera','action':'status'})
                self.assertFalse(manager.light_lock.locked())
            pairings.write_text('{')
            with patch('manager.YooseeClient') as factory:
                with self.assertRaisesRegex(ValueError,'vinculado'):manager.spotlight({'id':'camera','action':'status'})
                factory.assert_not_called()


if __name__ == '__main__':
    unittest.main()


class WindowsFallbackTests(unittest.TestCase):
    def test_broadcast_only_after_timeout_and_only_matching_peer(self):
        import socket
        reply = bytearray(102)
        struct.pack_into('<HH', reply, 0, 0x370, 102)
        struct.pack_into('<Q', reply, 28, 789)
        struct.pack_into('<H', reply, 44, 44879)
        sock = Mock()
        sock.getsockname.return_value = NETWORK['address'], 30000
        sock.recvfrom.side_effect = [socket.timeout(), (reply, ('192.168.50.21', 5020)), (reply, (CAMERA['host'], 5021))]
        with patch('yoosee_control.os.name', 'nt'), patch('yoosee_control.interfaces', return_value=[NETWORK]), \
                patch('yoosee_control.socket.socket', return_value=sock), patch('yoosee_control.time.monotonic', side_effect=[0,1,3,3,4]):
            with Client(CAMERA, PROFILE) as client:
                self.assertEqual(client.peer, (CAMERA['host'], 44879))
        self.assertEqual([c.args[1] for c in sock.sendto.call_args_list], [(CAMERA['host'],8899),('192.168.50.255',8899)])
        sock.setsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    def test_no_broadcast_on_large_network_and_bounded_timeout(self):
        for prefix, count in [(24,2),(16,1)]:
            sock = Mock()
            sock.getsockname.return_value = NETWORK['address'], 30000
            sock.recvfrom.side_effect = TimeoutError()
            network = dict(NETWORK, network='192.168.50.0/24' if prefix == 24 else '192.168.0.0/16')
            with patch('yoosee_control.os.name','nt'), patch('yoosee_control.interfaces', return_value=[network]), \
                    patch('yoosee_control.socket.socket', return_value=sock), patch('yoosee_control.time.monotonic',side_effect=[0,3,3,6]):
                with self.assertRaisesRegex(ValueError, 'não respondeu'):
                    with Client(CAMERA, PROFILE): pass
            self.assertEqual(sock.sendto.call_count,count)
