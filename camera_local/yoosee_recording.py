"""Read-only original-file download over the observed Yoosee LAN MTP profile."""
import struct
import time

from yoosee_mtp import Session
from yoosee_mtp_protocol import segment, stream_control
from yoosee_protocol import decode_mode1, encode_mode1, rc5_decrypt, rc5_schedule

MAX_FILE_BYTES = 64 * 1024 * 1024


class RecordingError(RuntimeError):
    pass


class OrderedMessages:
    """Bounded KCP ordering and fragment assembly, including duplicate ACKs."""
    def __init__(self):
        self.next = 0
        self.pending = {}
        self.parts = []
        self.expected = None
        self.size = 0

    def push(self, item):
        if item.sequence >= self.next + 128:
            return False, []
        if item.sequence < self.next or item.sequence in self.pending:
            return True, []
        if len(item.payload) > 2041 or item.fragment >= 128:
            raise RecordingError('Fragmento de gravação fora dos limites.')
        self.pending[item.sequence] = item
        messages = []
        while self.next in self.pending:
            current = self.pending.pop(self.next)
            self.next += 1
            if self.expected is not None and current.fragment != self.expected:
                raise RecordingError('Sequência fragmentada da gravação inválida.')
            self.parts.append(current.payload)
            self.size += len(current.payload)
            if self.size > 65535:
                raise RecordingError('Mensagem de gravação fora dos limites.')
            self.expected = current.fragment - 1
            if not current.fragment:
                messages.append(b''.join(self.parts))
                self.parts.clear()
                self.size = 0
                self.expected = None
        return True, messages


class FileStream:
    """Incremental trans_proto_v1 stream; verify identity/size before writing."""
    def __init__(self, start_ms, output, progress=lambda received, total: None):
        self.start_ms, self.output, self.progress = start_ms, output, progress
        self.buffer = bytearray()
        self.total = None
        self.received = 0
        self.prefix = bytearray()

    @property
    def complete(self):
        return self.total is not None and self.received == self.total

    def feed(self, data):
        if len(self.buffer) + len(data) > 131072:
            raise RecordingError('Buffer da gravação excedeu o limite.')
        self.buffer.extend(data)
        while len(self.buffer) >= 28:
            if self.buffer[:4] != b'\xff\xff\xff\x88' or self.buffer[5] not in (3, 4):
                raise RecordingError('Formato de transferência da gravação não compatível.')
            kind = self.buffer[5]
            length = struct.unpack_from('<H', self.buffer, 6)[0]
            if len(self.buffer) < 28 + length:
                break
            payload = bytes(self.buffer[28:28 + length])
            del self.buffer[:28 + length]
            if kind == 3:
                if len(payload) < 8 or payload[0] != 0:
                    raise RecordingError('Mensagem de gravação inválida.')
                command, body = payload[1], payload[8:]
                if command == 19:
                    if len(body) < 18:
                        raise RecordingError('Informações do arquivo incompletas.')
                    stamp, total, remaining, name_length = struct.unpack_from('<QIIH', body)
                    if (stamp != self.start_ms or total != remaining or not 24 <= total <= MAX_FILE_BYTES
                            or name_length > 1024 or len(body) != 18 + name_length
                            or self.total is not None):
                        raise RecordingError('A câmera retornou outro arquivo ou um tamanho incompatível.')
                    self.total = total
                    self.progress(0, total)
                elif command == 22:
                    raise RecordingError('A câmera recusou o download da gravação.')
                else:
                    raise RecordingError('Mensagem inesperada durante o download.')
            else:
                if self.total is None or self.received + length > self.total:
                    raise RecordingError('Tamanho da gravação não corresponde ao anunciado.')
                if len(self.prefix) < 12:
                    self.prefix.extend(payload[:12 - len(self.prefix)])
                if len(self.prefix) >= 8 and self.prefix[4:8] != b'ftyp':
                    raise RecordingError('O arquivo entregue não é um MP4 compatível.')
                self.output.write(payload)
                self.received += length
                self.progress(self.received, self.total)


class RecordingSession(Session):
    MAX_PACKETS = 200000
    MAX_BYTES = MAX_FILE_BYTES * 3

    def __init__(self, client, start_ms, output, cancelled=lambda: False, progress=lambda received, total: None):
        super().__init__(client)
        if type(start_ms) is not int or not 0 <= start_ms < 2**53:
            raise ValueError('Horário de gravação inválido.')
        self.params = struct.pack('<QI', start_ms, 0) + bytes(20)
        self.cancelled = cancelled
        self.file = FileStream(start_ms, output, progress)
        self.table = rc5_schedule(self.key)
        self.windows = {self.link: OrderedMessages(), self.command: OrderedMessages()}
        self.deadline = time.monotonic() + 125
        self.last_data = time.monotonic()
        packet = bytearray(decode_mode1(self.call, client.profile['id_key']))
        struct.pack_into('<II', packet, 136, 6, 1)  # FILE_DOWNLOAD, observed channel.
        packet[144:176] = self.params
        self.call = encode_mode1(packet, client.profile['id_key'])

    def control(self, operation, sequence):
        body = bytearray(stream_control(self.stream, operation))
        if operation == 1:
            struct.pack_into('<II', body, 16, 6, 1)
            body[24:56] = self.params
        self.send(segment(self.command, 81, sequence, int(time.monotonic() * 1000),
                          self.windows[self.command].next, body))

    def on_message(self, conversation, message):
        if not message or message[0] != 4:
            return super().on_message(conversation, message)
        if (conversation != self.link or len(message) < 4 or message[1] not in (1, 2)
                or struct.unpack_from('<H', message, 2)[0] != len(message)):
            raise RecordingError('Envelope de mídia da gravação inválido.')
        body = bytearray(message[4:])
        for offset in range(0, len(body) // 8 * 8, 8):
            body[offset:offset + 8] = rc5_decrypt(body[offset:offset + 8], self.table)
        self.file.feed(body)
        self.last_data = time.monotonic()

    def receive(self):
        if not self.closed and self.cancelled():
            raise RecordingError('Transferência cancelada.')
        return super().receive()

    def download(self):
        def receive_file(active):
            active.last_data = time.monotonic()
            active.reliable_media(0, stream_control(active.stream, 6))
            while not active.file.complete:
                if active.cancelled():
                    raise RecordingError('Transferência cancelada.')
                if time.monotonic() > active.deadline - 2 or time.monotonic() - active.last_data > 5:
                    raise RecordingError('A transferência da gravação parou de responder.')
                active.receive()
        result = self.run(receive_file)
        if not result['accepted'] or not self.file.complete or self.file.buffer:
            raise RecordingError('O arquivo da gravação ficou incompleto.')
        return self.file.received
