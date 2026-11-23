"""One bounded push-to-talk session; never records PCM or credentials to disk."""
import base64
import binascii
import queue
import secrets
import struct
import threading
import time

from yoosee_control import Client
from yoosee_mtp import Session
from yoosee_mtp_protocol import stream_control
from yoosee_audio import AmrEncoder, audio_format, microphone, audio_block, media_tlv

MAX_SECONDS = 15
CHUNK_BYTES = 2240  # Seven 160-sample mono signed-16 frames at announced 16 kHz.


class Talk:
    def __init__(self, camera, profile):
        self.camera, self.profile = camera, profile
        self.token = secrets.token_urlsafe(24)
        self.queue = queue.Queue(maxsize=3)
        self.stop_event = threading.Event()
        self.ready = threading.Event()
        self.finished = threading.Event()
        self.lock = threading.Lock()
        self.sequence = 0
        self.error = ''
        self.result = {}
        self.thread = threading.Thread(target=self.run, daemon=True, name='camera-talk')

    def start(self):
        self.thread.start()
        if not self.ready.wait(9) or self.error or self.finished.is_set():
            self.stop_event.set()
            raise ValueError(self.error or 'A câmera não iniciou o interfone.')
        return {'ok': True, 'session': self.token, 'max_seconds': MAX_SECONDS,
                'sample_rate': 16000, 'chunk_samples': CHUNK_BYTES // 2}

    def feed(self, sequence, encoded):
        if type(sequence) is not int or not isinstance(encoded, str) or len(encoded) > 3000:
            raise ValueError('Bloco de áudio inválido.')
        try:
            pcm = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError('Bloco de áudio inválido.') from None
        if len(pcm) != CHUNK_BYTES:
            raise ValueError('Tamanho do bloco de áudio inválido.')
        with self.lock:
            if self.stop_event.is_set() or self.finished.is_set():
                raise ValueError(self.error or 'Interfone encerrado. Inicie novamente para falar.')
            if sequence != self.sequence:
                self.stop_event.set()
                raise ValueError('Sequência de áudio perdida. Inicie novamente para falar.')
            try:
                self.queue.put_nowait((time.monotonic(), pcm))
            except queue.Full:
                self.stop_event.set()
                raise ValueError('O áudio ficou atrasado. Inicie novamente para falar.') from None
            self.sequence += 1
        return {'ok': True}

    def stop(self):
        self.stop_event.set()
        self.finished.wait(3)
        return {'ok': True, 'stopped': self.finished.is_set(),
                'close_acknowledged': self.result.get('close_acknowledged', False)}

    def run(self):
        encoder = None
        session = None
        try:
            encoder = AmrEncoder()
            with Client(self.camera, self.profile) as client:
                session = Session(client)
                # Includes setup and teardown; speech itself is limited separately.
                session.deadline = time.monotonic() + MAX_SECONDS + 10
                session.MAX_PACKETS = 16000
                session.MAX_BYTES = 16 * 1024 * 1024
                def speak(active):
                    sequence = 0
                    def send(body):
                        nonlocal sequence
                        current = sequence
                        sequence += 1
                        active.reliable_media(current, body)
                    send(stream_control(active.stream, 6))
                    try:
                        if self.stop_event.is_set():
                            return
                        send(media_tlv(audio_format() + microphone(True, secrets.randbits(32)), active.key))
                        started = last = time.monotonic()
                        self.ready.set()
                        while not self.stop_event.is_set() and time.monotonic() - started < MAX_SECONDS:
                            try:
                                queued, pcm = self.queue.get_nowait()
                            except queue.Empty:
                                if time.monotonic() - last > 1.2:
                                    break
                                active.receive()
                                continue
                            if self.stop_event.is_set():
                                break
                            if time.monotonic() - queued > .25:
                                raise ValueError('O áudio ficou atrasado. Inicie novamente para falar.')
                            samples = struct.unpack('<' + 'h' * (CHUNK_BYTES // 2), pcm)
                            frames = [encoder.encode(samples[i:i + 160]) for i in range(0, len(samples), 160)]
                            send(media_tlv(audio_block(frames, int(time.monotonic() * 1000000)), active.key))
                            last = time.monotonic()
                    finally:
                        try:
                            send(media_tlv(microphone(False, secrets.randbits(32)), active.key))
                        except (ValueError, OSError):
                            pass
                session.run(speak)
                if not session.result['accepted']:
                    raise ValueError('A câmera não aceitou o interfone.')
        except (OSError, ValueError):
            self.error = 'O interfone foi encerrado. Verifique a conexão e tente novamente.'
        except Exception:
            self.error = 'Não foi possível manter o interfone.'
        finally:
            self.stop_event.set()
            if session is not None:
                self.result = dict(session.result)
            if encoder is not None:
                encoder.close()
            while True:
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    break
            self.ready.set()
            self.finished.set()


class TalkService:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = None

    def start(self, camera, profile):
        with self.lock:
            if self.active is not None and not self.active.finished.is_set():
                raise BlockingIOError('Já existe um interfone ativo. Encerre-o antes de iniciar outro.')
            self.active = talk = Talk(camera, profile)
        return talk.start()

    def action(self, body):
        with self.lock:
            talk = self.active
            if (talk is None or body.get('id') != talk.camera['id']
                    or not isinstance(body.get('session'), str)
                    or not secrets.compare_digest(body['session'], talk.token)):
                raise ValueError('Sessão de interfone inválida.')
        if body.get('action') == 'stop':
            return talk.stop()
        if body.get('action') == 'chunk':
            return talk.feed(body.get('sequence'), body.get('pcm'))
        raise ValueError('Comando de interfone inválido.')

    def cancel(self):
        with self.lock:
            talk = self.active
        if talk is not None and not talk.finished.is_set():
            talk.stop()
