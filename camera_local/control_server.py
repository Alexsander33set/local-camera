#!/usr/bin/env python3
"""Local camera controls; ONVIF commands are bounded, never queued."""
import os
import collections
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from manager import Manager
from diagnostics import check as diagnose
BASE = Path(__file__).resolve().parent
CONFIG_PATH = Path(os.environ.get('CAMERA_LOCAL_CONFIG', BASE/'settings.json'))
MANAGER = Manager(CONFIG_PATH)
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
        self.send_header("Content-Security-Policy", f"default-src 'self'; script-src 'self'; style-src 'self'; frame-src {VIDEO_ORIGIN}; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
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
        assets = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8")}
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
        if self.path not in ("/api/move", "/api/stop", "/api/playback", "/api/discover", "/api/save", "/api/remove", "/api/rebind", "/api/preferences", "/api/diagnose"):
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
            if self.path == "/api/playback":
                allowed = {"mode", "time", "ready", "paused", "rate", "ranges", "decoded", "dropped", "ws", "pc", "framesDecoded", "framesDropped", "freezeCount", "packetsLost", "jitter", "bytesReceived", "signal", "ice", "error", "codecs"}
                PLAYBACK.append({"received": time.time(), **{k:v for k,v in body.items() if k in allowed}})
                return self.respond(200, {"ok": True})
            action = self.path.removeprefix('/api/')
            if action == 'diagnose':
                with MANAGER.lock:
                    camera = dict(MANAGER.camera(body.get('id')))
                return self.respond(200, {'ok': True, **diagnose(camera)})
            if action == 'discover':
                return self.respond(200, {'ok': True, 'catalog': MANAGER.scan(body.get('interface'))})
            if action in ('save', 'remove', 'rebind', 'preferences'):
                return self.respond(200, MANAGER.change(action, body))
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
    server.serve_forever()
