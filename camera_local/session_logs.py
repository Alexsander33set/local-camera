"""Private, bounded diagnostic logs. Persist only structured, allowlisted data."""
from datetime import datetime, timezone
from pathlib import Path
import json
from platform_io import lock_file, open_private
import io
import math
import os
import re
import secrets
import threading
import time
import zipfile

SESSION_BYTES = 1024 * 1024
MAX_SESSIONS = 10
RETENTION_DAYS = 7
SID = re.compile(r'^\d{8}T\d{12}Z-[a-f0-9]{16}$')
EVENTS = frozenset(('session_start', 'page_view', 'player_start', 'first_frame', 'player_stop', 'ws_open', 'ws_close',
                    'upstream_failure', 'waiting', 'playing', 'pause', 'recovery_attempt', 'recovered',
                    'manual_reload', 'visibility', 'online', 'offline', 'page_hide', 'media_error'))
CODES = frozenset(('denied', 'webrtc_failed', 'authentication', 'path', 'refused', 'timeout', 'unreachable', 'codec', 'unknown',
                   'port_open', 'none', 'network', 'decode', 'aborted', 'unsupported', 'stall', 'startup',
                   'websocket', 'server_error', 'playing', 'cooldown'))
NUMBERS = frozenset(('time', 'ready', 'rate', 'decoded', 'dropped', 'ws', 'framesDecoded', 'framesDropped',
                     'freezeCount', 'packetsLost', 'jitter', 'bytesReceived', 'elapsed_ms', 'attempt', 'close_code'))
STATES = {'quality': {'principal', 'leve'}, 'transport': {'mse', 'webrtc'},
          'mode': {'mse', 'webrtc', 'stable', 'fast'},
          'pc': {'none', 'new', 'connecting', 'connected', 'disconnected', 'failed', 'closed'},
          'signal': {'none', 'stable', 'closed', 'have-local-offer', 'have-remote-offer'},
          'ice': {'none', 'new', 'checking', 'connected', 'completed', 'disconnected', 'failed', 'closed'},
          'visibility': {'visible', 'hidden'}, 'page': {'home', 'recordings', 'cameras', 'cameras/edit', 'cameras/discover', 'preferences'}}


def classify_error(text):
    text = re.sub(r'\b(?:rtsp|rtsps|https?|wss?)://[^\s\"<>]+', '', str(text).lower())
    for code, terms in (('denied', ('10013', 'permission denied', 'forbidden by its access permissions')),
                        ('authentication', ('401', 'unauthorized', 'authentication failed')),
                        ('path', ('404', 'not found')), ('refused', ('refused',)),
                        ('timeout', ('timeout', 'timed out')), ('unreachable', ('no route', 'unreachable')),
                        ('codec', ('codec', 'unsupported', 'not supported'))):
        if any(term in text for term in terms):
            return code
    return 'unknown'


def metrics(raw):
    """Never persist arbitrary client strings, URLs, SDP, names or credentials."""
    if not isinstance(raw, dict):
        return {}
    result = {}
    for key in NUMBERS:
        value = raw.get(key)
        if type(value) in (int, float) and 0 <= value <= 1e15 and math.isfinite(value):
            result[key] = value
    for key, limit in (('width', 16384), ('height', 16384), ('first_frame_ms', 86400000)):
        if type(raw.get(key)) is int and 0 <= raw[key] <= limit:
            result[key] = raw[key]
    for key in ('paused', 'online'):
        if type(raw.get(key)) is bool:
            result[key] = raw[key]
    for key, choices in STATES.items():
        if isinstance(raw.get(key), str) and raw[key] in choices:
            result[key] = raw[key]
    for key in ('code', 'reason', 'connectivity'):
        if isinstance(raw.get(key), str) and raw[key] in CODES:
            result[key] = raw[key]
    if raw.get('error'):
        result['code'] = raw['error'] if isinstance(raw['error'], str) and raw['error'] in CODES else classify_error(raw['error'])
    ranges = raw.get('ranges')
    if isinstance(ranges, list):
        result['ranges'] = [pair for pair in ranges[:8] if isinstance(pair, list) and len(pair) == 2
                            and all(type(v) in (int, float) and 0 <= v <= 1e15 and math.isfinite(v) for v in pair)]
    return result


def utc():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


class SessionLogs:
    def __init__(self, root, max_bytes=SESSION_BYTES, max_sessions=MAX_SESSIONS, days=RETENTION_DAYS, build=''):
        self.root = Path(root)
        self.max_bytes, self.max_sessions, self.days = max_bytes, max_sessions, days
        self.lock = threading.RLock()
        self.last_sample = {}
        self.last_cleanup = 0
        self.build = build

    def _folder(self, name):
        if self.root.is_symlink():
            raise OSError('Invalid diagnostic directory.')
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root.chmod(0o700)
        folder = self.root / name
        if folder.is_symlink():
            raise OSError('Invalid diagnostic directory.')
        folder.mkdir(mode=0o700, exist_ok=True)
        folder.chmod(0o700)
        return folder

    def _write(self, path, record):
        payload = (json.dumps({'timestamp': utc(), **record}, ensure_ascii=False, allow_nan=False) + '\n').encode()
        if len(payload) > min(8192, self.max_bytes):
            return
        fd = open_private(self.root / '.write.lock', os.O_WRONLY | os.O_CREAT)
        with os.fdopen(fd, 'wb') as lock:
            lock_file(lock)
            if path.is_symlink():
                raise OSError('Invalid diagnostic file.')
            if path.exists() and path.stat().st_size + len(payload) > self.max_bytes:
                os.replace(path, path.with_suffix('.1.jsonl'))
            fd = open_private(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT)
            with os.fdopen(fd, 'ab') as stream:
                stream.write(payload)
            path.chmod(0o600)

    def prune(self, force=False):
        if not force and time.monotonic() - self.last_cleanup < 60:
            return
        folder = self._folder('sessions')
        sessions = {}
        for path in folder.glob('*.jsonl'):
            sid = path.name.split('.')[0]
            if SID.fullmatch(sid) and not path.is_symlink():
                sessions.setdefault(sid, []).append(path)
        cutoff = time.time() - self.days * 86400
        keep = set(sorted(sessions, reverse=True)[:self.max_sessions])
        for sid, paths in sessions.items():
            try:
                created = datetime.strptime(sid.split('-')[0], '%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                continue
            if sid not in keep or created < cutoff:
                for path in paths:
                    path.unlink(missing_ok=True)
                self.last_sample.pop(sid, None)
        self.last_cleanup = time.monotonic()

    def start(self, browser='other'):
        with self.lock:
            sid = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ-') + secrets.token_hex(8)
            record = {'event': 'session_start', 'process_id': os.getpid(),
                      'browser': browser if browser in ('chromium', 'firefox', 'safari') else 'other'}
            if re.fullmatch(r'[a-f0-9]{16}', self.build):
                record['build'] = self.build
            self._write(self._folder('sessions') / (sid + '.jsonl'), record)
            self.prune(force=True)
            return sid

    def record(self, sid, event, camera_id='', attempt_id='', data=None, sample=False):
        with self.lock:
            self.prune()
            if not isinstance(sid, str) or not SID.fullmatch(sid):
                return False
            path = self._folder('sessions') / (sid + '.jsonl')
            if not path.is_file() or path.is_symlink():
                return False
            if event != 'sample' and event not in EVENTS:
                raise ValueError('Evento de diagnóstico inválido.')
            now = time.monotonic()
            # One healthy snapshot per 30s per tab, plus immediate state changes and failures.
            cleaned = metrics(data)
            signature = (attempt_id,) + tuple(cleaned.get(k) for k in ('ready', 'paused', 'ws', 'pc', 'code'))
            previous = self.last_sample.get(sid)
            if sample and previous and now - previous[0] < 30 and signature == previous[1]:
                return True
            record = {'event': event, 'data': cleaned}
            if isinstance(camera_id, str) and re.fullmatch(r'[a-z][a-z0-9_]{0,39}', camera_id):
                record['camera_id'] = camera_id
            if isinstance(attempt_id, str) and re.fullmatch(r'(?:[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}|\d{13})', attempt_id):
                record['attempt_id'] = attempt_id
            self._write(path, record)
            if sample:
                self.last_sample[sid] = (now, signature)
            return True

    def service(self, name, event, data=None):
        if name not in ('video', 'controls'):
            raise ValueError('Invalid service.')
        with self.lock:
            folder = self._folder('services')
            path = folder / (name + '.jsonl')
            if path.exists() and not path.is_symlink() and datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date() != datetime.now(timezone.utc).date():
                os.replace(path, path.with_suffix('.1.jsonl'))
            # Drop whole service segments older than seven days before appending.
            for old in (path, path.with_suffix('.1.jsonl')):
                if old.exists() and not old.is_symlink() and old.stat().st_mtime < time.time() - self.days * 86400:
                    old.unlink()
            raw = data or {}
            cleaned = metrics(raw)
            for key in ('process_id', 'exit_code', 'count', 'duration_ms', 'revision', 'rtsp', 'skipped'):
                if type(raw.get(key)) in (int, float, bool) and math.isfinite(raw[key]):
                    cleaned[key] = raw[key]
            if isinstance(raw.get('run'), str) and re.fullmatch(r'[a-f0-9]{16}', raw['run']):
                cleaned['run'] = raw['run']
            if raw.get('stage') in ('read', 'write', 'connect'):
                cleaned['stage'] = raw['stage']
            if isinstance(raw.get('camera_id'), str) and re.fullmatch(r'[a-z][a-z0-9_]{0,39}', raw['camera_id']):
                cleaned['camera_id'] = raw['camera_id']
            self._write(path, {'event': event if re.fullmatch(r'[a-z_]{1,40}', event) else 'unknown', 'data': cleaned})

    def export(self):
        with self.lock:
            self.prune(force=True)
            output = io.BytesIO()
            with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.writestr('README.txt', 'Local diagnostics only. No images, passwords, URLs or private camera configuration.\nTimestamps are UTC. Each session is one page load.\n')
                for name in ('sessions', 'services'):
                    for path in self._folder(name).glob('*.jsonl'):
                        valid = SID.fullmatch(path.name.split('.')[0]) if name == 'sessions' else path.name in ('video.jsonl', 'video.1.jsonl', 'controls.jsonl', 'controls.1.jsonl')
                        if valid and path.is_file() and not path.is_symlink() and path.stat().st_size <= self.max_bytes:
                            archive.write(path, arcname=name + '/' + path.name)
            return output.getvalue()
