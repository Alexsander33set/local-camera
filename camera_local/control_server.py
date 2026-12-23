#!/usr/bin/env python3
"""Local camera controls; ONVIF commands are bounded, never queued."""
import os
import collections
import json
import hashlib
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from manager import Manager
from diagnostics import check as diagnose
from session_logs import SessionLogs, metrics, EVENTS
BASE = Path(__file__).resolve().parent
CONFIG_PATH = Path(os.environ.get('CAMERA_LOCAL_CONFIG', BASE/'settings.json'))
BUILD = hashlib.sha256(b''.join((BASE/name).read_bytes() for name in ('app.js','manager.py','web/player.js','web/video-rtc-stable.js'))).hexdigest()[:16]
LOGS = SessionLogs(CONFIG_PATH.parent/'logs', build=BUILD)
MANAGER = Manager(CONFIG_PATH, observer=lambda event, data: LOGS.service('controls', event, data))
PORT = MANAGER.config['panel_port']
VIDEO_ORIGIN = f"http://127.0.0.1:{MANAGER.config['video_port']}"
TOKEN = secrets.token_urlsafe(32)
PLAYBACK = collections.deque(maxlen=100)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, fmt, *args):
        pass

    def allowed_host(self):
        return self.headers.get("Sec-Fetch-Site") != "cross-site" and self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def respond(self, status, data, content_type="application/json; charset=utf-8"):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", f"default-src 'self'; script-src 'self'; style-src 'self'; frame-src {VIDEO_ORIGIN}; connect-src 'self'; media-src 'self' blob:; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if not self.allowed_host():
            return self.respond(403, {"error": "Host não permitido."})
        if self.path == "/api/playback":
            return self.respond(200, {"samples": list(PLAYBACK)})
        if self.path == "/api/status":
            return self.respond(200, {"service": "camera-local-controls", "csrf": TOKEN})
        if self.path == "/api/catalog":
            if not secrets.compare_digest(self.headers.get("X-Camera-Token", ""), TOKEN):
                return self.respond(403, {"error": "Atualize a página para continuar."})
            return self.respond(200, MANAGER.view())
        if self.path == '/api/logs/export':
            if not secrets.compare_digest(self.headers.get('X-Camera-Token', ''), TOKEN):
                return self.respond(403, {'error': 'Atualize a página para continuar.'})
            try:
                return self.respond(200, LOGS.export(), 'application/zip')
            except OSError:
                return self.respond(503, {'error': 'Não foi possível ler os registros locais.'})
        if self.path.startswith('/api/sd-file/'):
            if not secrets.compare_digest(self.headers.get('X-Camera-Token', ''), TOKEN):
                return self.respond(403, {'error': 'Atualize a página para continuar.'})
            try:
                stream, size, filename = MANAGER.recordings.open_file(self.path.removeprefix('/api/sd-file/'))
            except (OSError, ValueError):
                return self.respond(404, {'error': 'Gravação indisponível.'})
            with stream:
                self.send_response(200)
                self.send_header('Content-Type', 'video/mp4')
                self.send_header('Content-Length', str(size))
                self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.send_header('Content-Security-Policy', "default-src 'none'; frame-ancestors 'none'; sandbox")
                self.end_headers()
                try:
                    while chunk := stream.read(65536):
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, TimeoutError):
                    pass
            return
        assets = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8"),
                  "/marca.svg": ("marca.svg", "image/svg+xml")}
        assets.update({"/sd-media.js": ("sd-media.js", "text/javascript; charset=utf-8"),
                       "/sd-browser.js": ("sd-browser.js", "text/javascript; charset=utf-8"), "/talk.js": ("talk.js", "text/javascript; charset=utf-8"),
                       "/audio-capture.js": ("audio-capture.js", "text/javascript; charset=utf-8")})
        if self.path not in assets:
            return self.respond(404, {"error": "Não encontrado."})
        filename, mime = assets[self.path]
        try:
            return self.respond(200, (BASE / filename).read_bytes(), mime)
        except FileNotFoundError:
            return self.respond(503, {"error": "Painel em preparação."})

    def do_POST(self):
        if not self.allowed_host():
            return self.respond(403, {"error": "Host não permitido."})
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + self.headers.get("Host", ""):
            return self.respond(403, {"error": "Origem não permitida."})
        if not secrets.compare_digest(self.headers.get("X-Camera-Token", ""), TOKEN):
            return self.respond(403, {"error": "Atualize a página para continuar."})
        if self.path not in ("/api/move", "/api/stop", "/api/spotlight", "/api/sd-list", "/api/sd-media", "/api/talk", "/api/playback", "/api/session", "/api/events", "/api/discover", "/api/save", "/api/remove", "/api/rebind", "/api/preferences", "/api/diagnose"):
            return self.respond(404, {"error": "Não encontrado."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get("Transfer-Encoding") or not 0 < size <= 8192:
                raise ValueError("Requisição inválida.")
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("Formato inválido.")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("Requisição inválida.")
            if self.path == '/api/session':
                try:
                    agent = self.headers.get('User-Agent', '')
                    browser = 'firefox' if 'Firefox/' in agent else 'chromium' if 'Chrome/' in agent or 'Chromium/' in agent else 'safari' if 'Safari/' in agent else 'other'
                    return self.respond(200, {'ok': True, 'session_id': LOGS.start(browser)})
                except OSError:
                    return self.respond(200, {'ok': True, 'session_id': None, 'logging_available': False})
            if self.path == "/api/playback":
                cleaned = metrics(body)
                camera_id = body.get('camera_id')
                camera_id = camera_id if isinstance(camera_id, str) and camera_id in MANAGER.controllers else ''
                PLAYBACK.append({'received': time.time(), **cleaned})
                MANAGER.note_playback(camera_id, cleaned)
                try:
                    saved = LOGS.record(body.get('session_id'), 'sample', camera_id, body.get('attempt_id'), cleaned, sample=True)
                except OSError:
                    saved = True  # Disk failures must not interrupt playback or cause retry storms.
                return self.respond(200, {'ok': True, 'session_expired': bool(body.get('session_id')) and not saved})
            if self.path == '/api/events':
                if not isinstance(body.get('event'), str) or body['event'] not in EVENTS:
                    raise ValueError('Evento de diagnóstico inválido.')
                cleaned = metrics(body.get('data'))
                camera_id = body.get('camera_id')
                camera_id = camera_id if isinstance(camera_id, str) and camera_id in MANAGER.controllers else ''
                if body['event'] == 'upstream_failure' and cleaned.get('code') not in ('webrtc_failed', 'denied'):
                    with MANAGER.lock:
                        current = next((dict(c) for c in MANAGER.config['cameras'] if c['id'] == body.get('camera_id')), None)
                    if current:
                        cleaned['connectivity'] = diagnose(current)['code']
                try:
                    saved = LOGS.record(body.get('session_id'), body['event'], camera_id, body.get('attempt_id'), cleaned)
                except OSError:
                    saved = True
                return self.respond(200, {'ok': True, 'session_expired': bool(body.get('session_id')) and not saved})
            action = self.path.removeprefix('/api/')
            if action == 'diagnose':
                with MANAGER.lock:
                    camera = dict(MANAGER.camera(body.get('id')))
                return self.respond(200, {'ok': True, **diagnose(camera)})
            if action == 'discover':
                return self.respond(200, {'ok': True, 'catalog': MANAGER.scan(body.get('interface'), automatic=body.get('automatic') is True)})
            if action == 'spotlight':
                return self.respond(200, MANAGER.spotlight(body))
            if action == 'talk':
                return self.respond(200, MANAGER.talk(body))
            if action == 'sd-media':
                return self.respond(200, MANAGER.sd_media(body))
            if action == 'sd-list':
                return self.respond(200, MANAGER.sd_list(body))
            if action in ('save', 'remove', 'rebind', 'preferences'):
                result = MANAGER.change(action, body)
                MANAGER.observe('configuration_' + action, revision=MANAGER.revision)
                return self.respond(200, result)
            # Stop remains available while a move holds the catalog lock.
            if action == 'stop':
                controller = MANAGER.controllers.get(body.get('id'))
                if controller is None:
                    raise ValueError('Câmera não encontrada.')
                result = controller.stop()
            else:
                if not MANAGER.lock.acquire(blocking=False):
                    raise BlockingIOError('Aguarde a operação em andamento.')
                try:
                    controller = MANAGER.controllers.get(body.get('id'))
                    if controller is None:
                        raise ValueError('Câmera não encontrada.')
                    result = controller.move(body.get('direction'))
                finally:
                    MANAGER.lock.release()
            self.respond(200, {"ok": True, **result})
        except BlockingIOError as exc:
            self.respond(409, {"error": str(exc)})
        except json.JSONDecodeError:
            self.respond(400, {"error": "JSON inválido."})
        except (ValueError, TypeError) as exc:
            self.respond(400, {"error": str(exc) if isinstance(exc, ValueError) else "Comando inválido."})
        except Exception:
            self.respond(502, {"error": "A câmera não confirmou o comando. Confira a conexão e use Parar se necessário."})


if __name__ == "__main__":
    threading.Thread(target=MANAGER.background, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    import signal
    def terminate(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, terminate)
    if os.name == 'nt':
        from windows_service import on_stop
        on_stop('controls', server.shutdown)
    try:
        server.serve_forever()
    finally:
        MANAGER.talk_service.cancel()
        MANAGER.recordings.reset()
        server.server_close()
