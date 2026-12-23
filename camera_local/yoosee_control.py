"""Bounded local spotlight controls for a camera paired from an owned capture."""
import ipaddress
import os
import json
from pathlib import Path
import secrets
import socket
import struct
import time

from discovery import interfaces
from yoosee_discovery import make_probe, parse_reply
from yoosee_protocol import acknowledgement, decode_mode1, encode_mode1


def load_pairings(path):
    try:
        with Path(path).open('rb') as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            return {}
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('devices'), dict):
            return {}
        result = {}
        for device, profile in data['devices'].items():
            if not isinstance(device, str) or not device.isdecimal() or not 0 < int(device) < 2**64:
                continue
            if not isinstance(profile, dict):
                continue
            try:
                client, transport = (int(profile[name]) for name in ('client_id', 'transport_id'))
                key = bytes.fromhex(profile['id_key'])
            except (KeyError, TypeError, ValueError):
                continue
            if 0 < client < 2**64 and 0 < transport < 2**64 and len(key) == 12:
                result[device] = {'client_id': client, 'transport_id': transport, 'id_key': key}
        return result
    except (OSError, ValueError, UnicodeDecodeError):
        return {}


class Client:
    def __init__(self, camera, profile):
        self.host = str(ipaddress.IPv4Address(camera['host']))
        self.device_id = int(camera['yoosee_id'])
        self.profile = profile
        self.sock = None
        self.peer = None

    def __enter__(self):
        host = ipaddress.IPv4Address(self.host)
        selected = next((item for item in interfaces()
                         if host in ipaddress.IPv4Network(item['network'])
                         and self.host != item['address']), None)
        if selected is None:
            raise ValueError('A câmera precisa estar na rede local diretamente conectada.')
        net = ipaddress.IPv4Network(selected['network'])
        if host in (net.network_address, net.broadcast_address):
            raise ValueError('Endereço de câmera inválido.')
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.bind((selected['address'], 0))
            self.sock.settimeout(.2)
            self.sock.sendto(make_probe(secrets.randbits(32), self.sock.getsockname()[1]), (self.host, 8899))
            deadline = time.monotonic() + 2
            fallback = os.name == 'nt' and 24 <= net.prefixlen <= 30
            received = 0
            while received < 128:
                if time.monotonic() >= deadline:
                    if not fallback:
                        break
                    # Only the credential-free probe may use broadcast. Replies still need the saved IP and ID.
                    fallback = False
                    self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    self.sock.sendto(make_probe(secrets.randbits(32), self.sock.getsockname()[1]),
                                     (str(net.broadcast_address), 8899))
                    deadline = time.monotonic() + 2
                try:
                    raw, peer = self.sock.recvfrom(1025)
                except socket.timeout:
                    continue
                received += 1
                if peer[0] != self.host:
                    continue
                reply = parse_reply(raw, peer[0], selected['network'])
                if reply is None:
                    continue
                if reply['yoosee_id'] != str(self.device_id):
                    raise ValueError('O endereço anuncia outra câmera. Atualize o endereço no painel.')
                # This offset is confirmed for the observed 102-byte response only.
                if len(raw) != 102:
                    raise ValueError('Resposta de descoberta Yoosee não compatível.')
                port = struct.unpack_from('<H', raw, 44)[0]
                if not port:
                    raise ValueError('A câmera não anunciou a porta de controle.')
                self.peer = (self.host, port)
                return self
            raise ValueError('A câmera não respondeu à descoberta local. Confira o endereço.')
        except BaseException:
            self.sock.close()
            raise

    def __exit__(self, *_):
        self.sock.close()

    def exchange(self, domain, command, body, accept):
        stamp = secrets.randbits(32)
        payload = bytes((domain, command, 0, 0)) + struct.pack('<I', stamp) + body
        packet = bytearray(52 + len(payload))
        packet[:2] = b'\x7e\xb9'
        struct.pack_into('<H', packet, 2, len(packet))
        struct.pack_into('<Q', packet, 4, self.profile['transport_id'])
        struct.pack_into('<I', packet, 12, secrets.randbits(32))
        # Offset 20 is an option field (including compression), NOT a sequence.
        packet[22:24] = b'\x05\x02'
        struct.pack_into('<IQQIH', packet, 24, 2, self.device_id, self.profile['client_id'], secrets.randbits(31), len(payload))
        packet[52:] = payload
        self.sock.sendto(encode_mode1(packet, self.profile['id_key']), self.peer)
        deadline = time.monotonic() + 3
        received = 0
        while time.monotonic() < deadline and received < 256:
            try:
                raw, peer = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            received += 1
            if peer != self.peer:
                continue
            try:
                response = decode_mode1(raw, self.profile['id_key'])
            except ValueError:
                continue
            if response[20] & 1 or response[23] & 1:
                continue  # Compression/time trailers not used in this profile.
            if response[22] & 12 in (4, 12):
                self.sock.sendto(acknowledgement(response, self.profile['id_key']), peer)
            if (len(response) < 60 or response[1] != 0xb9 or response[52] != domain
                    or struct.unpack_from('<I', response, 56)[0] != stamp
                    or struct.unpack_from('<QQ', response, 28) != (self.profile['client_id'], self.device_id)
                    or struct.unpack_from('<H', response, 48)[0] != len(response) - 52):
                continue
            result = accept(response[53], response[60:])
            if result is not None:
                return result
        raise ValueError('A câmera não confirmou a consulta. Consulte novamente antes de tentar alterar o estado.')

    def request(self, obj):
        def accept(command, body):
            if command != 0:
                return None
            try:
                result = json.loads(body)
            except (ValueError, UnicodeDecodeError):
                return None
            if isinstance(result, dict) and type(result.get('type')) is int and result['type'] == obj['type']:
                return result
            return None
        return self.exchange(1, 255, json.dumps(obj, separators=(',', ':')).encode(), accept)

    def light_status(self):
        data = self.request({'type': 12}).get('data')
        status = data.get('whiteLightStatus') if isinstance(data, dict) else None
        if type(status) is not int or status not in (0, 1):
            raise ValueError('Esta câmera não retornou um estado de luz compatível.')
        return bool(status)

    def set_light(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('Estado de luz inválido.')
        result = self.request({'type': 11, 'data': {'whiteLightCtrl': int(enabled), 'whiteLightStatus': 0}})
        error = result.get('err', result.get('errCode'))
        if type(error) is not int or error != 0:
            raise ValueError('A câmera recusou a alteração da luz.')
        status = self.light_status()
        if status != enabled:
            raise ValueError('A câmera aceitou o pedido, mas ainda não confirmou o estado solicitado.')
        return status
