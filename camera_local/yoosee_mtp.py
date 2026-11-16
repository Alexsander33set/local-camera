"""Bounded experimental LAN MTP session; no cloud, logging or capture replay."""
import secrets
import socket
import struct
import time
from yoosee_protocol import acknowledgement, decode_mode1, encode_mode1
from yoosee_mtp_protocol import ReceiveWindow, meter_ack, segment, segments, stream_control, stream_reply

def calling(profile, device, local_ip, link, stream, key, nonce):
    if len(key) != 8 or not 0 < link < 0x80000000 or not 0 < stream < 0x80000000:
        raise ValueError('Invalid MTP session parameters')
    raw = bytearray(177)
    raw[:2] = b'\x7e\xa4'
    struct.pack_into('<H', raw, 2, len(raw))
    struct.pack_into('<Q', raw, 4, profile['transport_id'])
    struct.pack_into('<I', raw, 12, nonce)
    raw[22:24] = b'\x05\x02'
    struct.pack_into('<H', raw, 24, 0x4583)
    struct.pack_into('<IQQ', raw, 28, link, profile['client_id'], device)
    raw[50] = 1
    raw[64:68] = socket.inet_aton(local_ip)
    raw[120:128] = key
    struct.pack_into('<III', raw, 132, stream, 1, 1)
    raw[144], raw[167], raw[176] = 2, 0x12, 2
    return encode_mode1(raw, profile['id_key'])


class Session:
    MAX_PACKETS = 4096
    MAX_BYTES = 4 * 1024 * 1024

    def __init__(self, client):
        self.client = client
        self.link = secrets.randbits(24) | 0x01000000
        self.stream = secrets.randbits(31) or 1
        self.nonce = secrets.randbits(32)
        self.command = self.link ^ 0x80000000
        self.windows = {self.link: ReceiveWindow(), self.command: ReceiveWindow()}
        self.key = secrets.token_bytes(8)
        self.pending = set()
        self.call = calling(client.profile, client.device_id, client.sock.getsockname()[0],
                            self.link, self.stream, self.key, self.nonce)
        self.result = {'accepted': False, 'close_acknowledged': False,
                       'calling_acknowledged': False, 'meter_replies': 0,
                       'received_packets': 0, 'received_bytes': 0, 'invalid_packets': 0}
        self.closed = False
        self.close_sequence = None
        self.sent_packets = 0
        self.deadline = time.monotonic() + 10

    def send(self, raw):
        if self.sent_packets >= self.MAX_PACKETS or time.monotonic() >= self.deadline:
            raise ValueError('Limite do diagnóstico MTP atingido.')
        self.client.sock.sendto(raw, self.client.peer)
        self.sent_packets += 1

    def control(self, operation, sequence):
        self.send(segment(self.command, 81, sequence, int(time.monotonic() * 1000),
                          self.windows[self.command].next, stream_control(self.stream, operation)))

    def receive(self):
        try:
            raw, peer = self.client.sock.recvfrom(2048)
        except socket.timeout:
            return
        # Count even rejected senders so noisy networks cannot keep this loop alive.
        self.result['received_packets'] += 1
        self.result['received_bytes'] += len(raw)
        if (self.result['received_packets'] > self.MAX_PACKETS
                or self.result['received_bytes'] > self.MAX_BYTES):
            raise ValueError('Limite de recepção MTP atingido.')
        if peer != self.client.peer:
            return
        try:
            if raw[:2] == b'\xc0\x90':
                ack = meter_ack(raw, self.link, self.client.profile['client_id'], self.client.device_id)
                if ack is not None:
                    self.send(ack)
                    self.result['meter_replies'] += 1
            elif raw[:1] in (b'\x7e', b'\x7f'):
                packet = decode_mode1(raw, self.client.profile['id_key'])
                if (packet[1] != 0xa4 or struct.unpack_from('<Q', packet, 4)[0] != self.client.device_id
                        or struct.unpack_from('<I', packet, 12)[0] != self.nonce):
                    return
                if len(packet) == 32 and packet[22] & 12 == 0:
                    error = struct.unpack_from('<I', packet, 28)[0]
                    self.result['calling_acknowledged'] = error == 0
                elif packet[22] & 12 in (4, 12):
                    self.send(acknowledgement(packet, self.client.profile['id_key']))
            elif raw[:2] == b'\xc0\x10':
                for item in segments(raw):
                    window = self.windows.get(item.conversation)
                    if window is None:
                        continue
                    if item.command == 82:
                        self.pending.discard((item.conversation, item.sequence))
                        if (item.conversation == self.command and self.close_sequence is not None
                                and item.sequence == self.close_sequence):
                            self.result['close_acknowledged'] = True
                    elif item.command == 84:
                        continue
                    elif item.command == 83:
                        self.send(segment(item.conversation, 84, 0, 0, window.next))
                    elif item.command == 81:
                        accepted, messages = window.push(item)
                        if accepted:
                            self.send(segment(item.conversation, 82, item.sequence, item.timestamp, window.next))
                        for message in messages:
                            reply = stream_reply(message, self.stream)
                            if reply is None:
                                continue
                            op, error = reply
                            if op == 3 or (op == 2 and error):
                                self.result['rejected'] = True
                            elif op == 2 and item.conversation == self.command:
                                self.result['accepted'] = True
        except ValueError:
            self.result['invalid_packets'] += 1

    def reliable_media(self, sequence, payload):
        identity = (self.link, sequence)
        self.pending.add(identity)
        deadline = min(self.deadline, time.monotonic() + .8)
        retry = 0
        try:
            while identity in self.pending and time.monotonic() < deadline:
                now = time.monotonic()
                if now >= retry:
                    self.send(segment(self.link, 81, sequence, int(now * 1000),
                                      self.windows[self.link].next, payload))
                    retry = now + .15
                self.receive()
            if identity in self.pending:
                raise ValueError('A câmera não confirmou o bloco de mídia.')
        finally:
            self.pending.discard(identity)

    def close(self):
        if self.closed:
            return
        self.closed = True
        # INIT sequence 0 is retried unchanged; CLOSE occupies the next slot.
        self.close_sequence = 1
        deadline = min(self.deadline, time.monotonic() + 1.5)
        retry = 0
        try:
            while time.monotonic() < deadline and not self.result['close_acknowledged']:
                now = time.monotonic()
                if now >= retry:
                    self.control(4, self.close_sequence)
                    retry = now + .25
                self.receive()
        except (OSError, ValueError):
            # The caller reports close_acknowledged=false; never infer success.
            pass

    def run(self, on_ready=None):
        self.client.sock.settimeout(.05)
        end = time.monotonic() + 6
        next_call = next_init = 0
        call_attempts = 0
        try:
            while time.monotonic() < end and not self.result['accepted']:
                now = time.monotonic()
                if now >= next_call and call_attempts < 3:
                    self.send(self.call)
                    call_attempts += 1
                    next_call = now + 1
                if now >= next_init:
                    self.control(1, 0)
                    next_init = now + .25
                self.receive()
                if self.result.get('rejected'):
                    break
            if self.result['accepted'] and on_ready is not None:
                on_ready(self)
        finally:
            self.close()
        return dict(self.result)
