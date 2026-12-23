"""Private, bounded original SD-file cache and jobs selected from real listings."""
from collections import OrderedDict
import datetime
import os
from platform_io import open_private
from pathlib import Path
import re
import secrets
import shutil
import stat
import struct
import tempfile
import threading
import time

from yoosee_control import Client
from yoosee_recording import RecordingSession, RecordingError, MAX_FILE_BYTES
from yoosee_sd import list_timeline
from sd_export import MAX_EXPORT_SOURCE_BYTES, ExportError, encode_range, export_tools, plan_range, validate_range

IDENTIFIER = re.compile(r'^[A-Za-z0-9_-]{32}$')
EXPORT_DIRECTORY = re.compile(r'^[A-Za-z0-9_-]{32}-export-[a-z0-9_]{8}$')


def inspect_mp4(stream):
    """Check top-level completeness and bounded codec metadata, without decoding."""
    size = stream.seek(0, 2)
    if not 24 <= size <= MAX_FILE_BYTES:
        raise RecordingError('Tamanho de MP4 fora do limite.')
    found, codecs, count = set(), [], 0
    def walk(start, end, depth=0):
        nonlocal count
        position = start
        while position < end:
            if depth > 6 or end - position < 8 or count >= 10000:
                raise RecordingError('Estrutura MP4 incompleta ou fora dos limites.')
            count += 1
            stream.seek(position)
            header = stream.read(8)
            length, kind = struct.unpack('>I4s', header)
            header_size = 8
            if length == 1:
                extra = stream.read(8)
                if len(extra) != 8: raise RecordingError('Cabeçalho MP4 incompleto.')
                length = struct.unpack('>Q', extra)[0]; header_size = 16
            elif length == 0:
                length = end - position
            if length < header_size or length > end - position:
                raise RecordingError('O MP4 está truncado.')
            if depth == 0: found.add(kind)
            if kind in (b'moov', b'trak', b'mdia', b'minf', b'stbl'):
                walk(position + header_size, position + length, depth + 1)
            elif kind == b'stsd':
                if length < header_size + 8 or length > 1024 * 1024:
                    raise RecordingError('Descrição de mídia inválida.')
                stream.seek(position + header_size)
                body = stream.read(length - header_size)
                entries = struct.unpack_from('>I', body, 4)[0]
                offset = 8
                if entries > 16: raise RecordingError('Quantidade de codecs fora do limite.')
                for _ in range(entries):
                    if offset + 8 > len(body): raise RecordingError('Codec MP4 incompleto.')
                    entry_size, codec = struct.unpack_from('>I4s', body, offset)
                    if entry_size < 8 or offset + entry_size > len(body): raise RecordingError('Codec MP4 inválido.')
                    codecs.append(codec.decode('ascii', errors='replace'))
                    offset += entry_size
                if offset != len(body): raise RecordingError('Descrição MP4 inconsistente.')
            position += length
    walk(0, size)
    if not {b'ftyp', b'moov', b'mdat'} <= found or not codecs:
        raise RecordingError('MP4 sem os dados necessários para reprodução.')
    stream.seek(0)
    return {'bytes': size, 'codecs': codecs,
            'browser_compatible': 'avc1' in codecs and all(c in ('avc1', 'mp4a') for c in codecs)}


def identity(camera):
    return tuple(camera.get(k, '') for k in ('id', 'host', 'yoosee_id'))


class Job:
    def __init__(self, camera, profile, entry, directory):
        self.id = secrets.token_urlsafe(24)
        self.camera, self.profile, self.entry = dict(camera), profile, dict(entry)
        self.path = directory / (self.id + '.mp4')
        self.partial = directory / (self.id + '.part')
        self.lock = threading.Lock()
        self.cancel_event, self.finished = threading.Event(), threading.Event()
        self.lease = self.created = time.monotonic()
        self.state, self.received, self.total, self.error = 'loading', 0, 0, ''
        self.phase, self.files_done, self.files_total = 'download', 0, 0
        self.metadata = {}
        stamp = datetime.datetime.fromtimestamp(entry['start_ms'] / 1000, datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        self.filename = f'gravacao-{stamp}.mp4'
        self.thread = threading.Thread(target=self.run, daemon=True, name='camera-sd-download')

    def cancelled(self):
        return self.cancel_event.is_set() or time.monotonic() - self.lease > 15

    def progress(self, received, total):
        with self.lock:
            self.received, self.total = received, total

    def snapshot(self):
        with self.lock:
            self.lease = time.monotonic()
            return {'ok': True, 'job': self.id, 'id': self.camera['id'], 'state': self.state,
                    'received': self.received, 'total': self.total, 'filename': self.filename,
                    'error': self.error, 'phase': self.phase,
                    'files_done': self.files_done, 'files_total': self.files_total, **self.metadata}

    def download(self, entry, path):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as output, Client(self.camera, self.profile) as client:
            session = RecordingSession(client, entry['start_ms'], output, self.cancelled, self.progress)
            session.download()

    def build(self):
        self.download(self.entry, self.partial)

    def run(self):
        try:
            self.build()
            if self.cancelled(): raise RecordingError('Transferência cancelada.')
            with self.partial.open('rb') as stream:
                metadata = inspect_mp4(stream)
            with self.lock:
                if self.cancelled(): raise RecordingError('Transferência cancelada.')
                os.replace(self.partial, self.path)
                self.total = self.received = metadata['bytes']
                self.metadata, self.state = metadata, 'ready'
        except ExportError as error:
            with self.lock:
                self.state = 'cancelled' if self.cancelled() else 'error'
                self.error = '' if self.state == 'cancelled' else str(error)
        except (RecordingError, ValueError):
            with self.lock:
                self.state = 'cancelled' if self.cancelled() else 'error'
                self.error = '' if self.state == 'cancelled' else 'Não foi possível obter um MP4 completo. Atualize a lista e tente novamente.'
        except Exception:
            with self.lock:
                self.state, self.error = 'error', 'Falha ao transferir a gravação. Confira a câmera e o espaço em disco.'
        finally:
            try:
                self.partial.unlink(missing_ok=True)
                if self.cancelled(): self.path.unlink(missing_ok=True)
            finally:
                self.profile = None
                self.finished.set()

    def cancel(self):
        self.cancel_event.set()
        self.finished.wait(3)
        with self.lock:
            if self.state == 'ready': self.state = 'cancelled'
            self.path.unlink(missing_ok=True)
        return {'ok': True, 'stopped': self.finished.is_set()}


class RangeJob(Job):
    def __init__(self, camera, profile, start, end, directory, codecs, listing_lock):
        super().__init__(camera, profile, {'start_ms': start}, directory)
        self.phase = 'index'
        self.start, self.end, self.codecs, self.listing_lock = start, end, codecs, listing_lock
        self.filename = self.filename.replace('gravacao-', 'trecho-', 1)

    def cancelled(self):
        return super().cancelled() or (self.state == 'loading' and time.monotonic() - self.created > 410)

    def build(self):
        if not self.listing_lock.acquire(timeout=2):
            raise ExportError('Há outra consulta ao cartão em andamento. Tente novamente.')
        try:
            with Client(self.camera, self.profile) as client:
                result = list_timeline(client, self.start, self.end - 1)
        finally:
            self.listing_lock.release()
        plan = plan_range(result['entries'], self.start, self.end)
        with self.lock:
            self.phase, self.files_total = 'download', len(plan)
        with tempfile.TemporaryDirectory(prefix=self.id + '-export-', dir=self.path.parent) as folder:
            sources, size = [], 0
            for index, (entry, offset, duration, gap) in enumerate(plan):
                if self.cancelled():
                    raise RecordingError('Transferência cancelada.')
                path = Path(folder) / f'{index}.mp4'
                self.download(entry, path)
                with path.open('rb') as stream:
                    size += inspect_mp4(stream)['bytes']
                if size > MAX_EXPORT_SOURCE_BYTES:
                    raise ExportError('Os arquivos de origem excedem o limite. Escolha um intervalo menor.')
                sources.append((path, offset, duration, gap))
                with self.lock:
                    self.files_done = index + 1
            with self.lock:
                self.phase = 'encode'
            # Claim a private path before the encoder opens it for writing.
            fd = os.open(self.partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(fd)
            encode_range(self.codecs, sources, self.partial, self.end - self.start, MAX_FILE_BYTES, self.cancelled)


class Recordings:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.lock = threading.RLock()
        self.entries = OrderedDict()
        self.job = None
        self.prepared = False

    def remember(self, camera, entries):
        with self.lock:
            now = time.monotonic()
            result = []
            for entry in entries:
                token = secrets.token_urlsafe(24)
                self.entries[token] = (now, identity(camera), dict(entry))
                result.append({**entry, 'recording_id': token})
            while len(self.entries) > 200:
                self.entries.popitem(last=False)
            return result

    def prepare(self):
        if self.prepared: return
        if self.directory.is_symlink(): raise ValueError('Cache de gravações inválido.')
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.directory.chmod(0o700)
        # Remove only filenames generated by this service, including crash leftovers.
        for path in self.directory.iterdir():
            if path.suffix in ('.mp4', '.part') and IDENTIFIER.fullmatch(path.stem) and not path.is_dir():
                path.unlink()
            elif EXPORT_DIRECTORY.fullmatch(path.name) and not path.is_symlink() and path.is_dir():
                shutil.rmtree(path)
        self.prepared = True

    def start(self, camera, profile, recording_id):
        with self.lock:
            if not isinstance(recording_id, str): raise ValueError('Selecione uma gravação da lista.')
            selected = self.entries.get(recording_id)
            if selected is None or time.monotonic() - selected[0] > 600 or selected[1] != identity(camera):
                raise ValueError('A seleção da gravação expirou. Consulte a lista novamente.')
            return self.start_job(Job(camera, profile, selected[2], self.directory))

    def start_export(self, camera, profile, start, end, listing_lock):
        validate_range(start, end)
        codecs = export_tools()
        if codecs is None:
            raise ExportError('Instale o pacote FFmpeg para baixar um intervalo.')
        with self.lock:
            return self.start_job(RangeJob(camera, profile, start, end, self.directory, codecs, listing_lock))

    def start_job(self, job):
        if self.job is not None:
            if not self.job.finished.is_set(): raise BlockingIOError('Já existe uma transferência. Cancele-a antes de iniciar outra.')
            self.job.cancel()
        self.prepare()
        self.job = job
        job.thread.start()
        return job.snapshot()

    def get(self, job_id, camera_id=None):
        if (not isinstance(job_id, str) or not IDENTIFIER.fullmatch(job_id) or self.job is None
                or not secrets.compare_digest(job_id, self.job.id)
                or (camera_id is not None and camera_id != self.job.camera['id'])):
            raise ValueError('Transferência indisponível. Selecione a gravação novamente.')
        return self.job

    def action(self, body):
        with self.lock:
            if not isinstance(body.get('id'), str): raise ValueError('Câmera não informada.')
            job = self.get(body.get('job'), body['id'])
            if body.get('action') == 'status': return job.snapshot()
            if body.get('action') in ('cancel', 'release'): return job.cancel()
            raise ValueError('Ação de gravação inválida.')

    def open_file(self, job_id):
        with self.lock:
            job = self.get(job_id)
            with job.lock:
                if job.state != 'ready' or job.cancelled(): raise ValueError('Gravação ainda não disponível.')
                fd = open_private(job.path, os.O_RDONLY)
                stream = os.fdopen(fd, 'rb')
                size = os.fstat(fd).st_size
                if not stat.S_ISREG(os.fstat(fd).st_mode) or size != job.total:
                    stream.close(); raise ValueError('Arquivo de gravação inválido.')
                job.lease = time.monotonic()
                return stream, size, job.filename

    def cleanup(self):
        with self.lock:
            now = time.monotonic()
            self.entries = OrderedDict((k, v) for k, v in self.entries.items() if now - v[0] <= 600)
            if self.job and now - self.job.lease > 15:
                self.job.cancel()

    def reset(self):
        with self.lock:
            self.entries.clear()
            if self.job: self.job.cancel()
