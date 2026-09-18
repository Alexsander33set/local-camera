#!/usr/bin/env python3
"""Local camera controls; ONVIF commands are bounded, never queued."""
import base64
import datetime
import hashlib
import os
import re
import urllib.parse
import collections
import http.client
import json
import secrets
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
from settings import read
from xml.sax.saxutils import escape
CONFIG = read()
HOST = CONFIG['host']
PORT = CONFIG['panel_port']
VIDEO_ORIGIN = f"http://127.0.0.1:{CONFIG['video_port']}"
TOKEN = secrets.token_urlsafe(32)
PLAYBACK = collections.deque(maxlen=100)
PTZ = "http://www.onvif.org/ver20/ptz/wsdl"
PROFILE = CONFIG['profile']
USERNAME = CONFIG['username']
PASSWORD = CONFIG['password']
LOCK = threading.Lock()
DIRECTIONS = {"left": (-0.5, 0), "right": (0.5, 0), "up": (0, 0.5), "down": (0, -0.5)}


def soap(operation, inner, after_send=None):
    nonce = os.urandom(16)
    created = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + PASSWORD.encode()).digest()).decode()
    security = (f'<s:Header><Security s:mustUnderstand="1" xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">'
                f'<UsernameToken><Username>{escape(USERNAME)}</Username>'
                f'<Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">{digest}</Password>'
                f'<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">{base64.b64encode(nonce).decode()}</Nonce>'
                f'<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">{created}</Created></UsernameToken></Security></s:Header>')
    payload = (f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
               f'{security}<s:Body><{operation} xmlns="{PTZ}"><ProfileToken>{PROFILE}</ProfileToken>'
               f'{inner}</{operation}></s:Body></s:Envelope>').encode()
    conn = http.client.HTTPConnection(HOST, CONFIG['onvif_port'], timeout=1.5)
    try:
        conn.request("POST", CONFIG['ptz_path'], body=payload,
                     headers={"Content-Type": f'application/soap+xml; charset=utf-8; action="{PTZ}/{operation}"', "Connection": "close"})
        if after_send:
            after_send()
        try:
            response = conn.getresponse()
        except http.client.RemoteDisconnected:
            if operation == "Stop":
                return {"acknowledged": False}
            raise
        data = response.read(65536)
        if response.status != 200:
            raise RuntimeError("A câmera recusou o comando.")
        root = ET.fromstring(data)
        if root.find(".//{http://www.w3.org/2003/05/soap-envelope}Fault") is not None:
            raise RuntimeError("O firmware não aceitou o comando.")
        if root.find(f".//{{{PTZ}}}{operation}Response") is None:
            raise RuntimeError("Resposta inesperada da câmera.")
        return {"acknowledged": True}
    finally:
        conn.close()


def stop():
    return soap("Stop", "<PanTilt>true</PanTilt><Zoom>true</Zoom>")


def move(direction):
    if not CONFIG["ptz_enabled"]:
        raise ValueError("Movimento desativado nesta configuração.")
    if direction not in DIRECTIONS:
        raise ValueError("Direção inválida.")
    if not LOCK.acquire(blocking=False):
        raise BlockingIOError("Aguarde o movimento terminar.")
    timer = None
    stop_errors = []
    def bounded_stop():
        try:
            stop()
        except Exception:
            stop_errors.append(True)
    def schedule_stop():
        nonlocal timer
        timer = threading.Timer(CONFIG["step_seconds"], bounded_stop)
        timer.daemon = True
        timer.start()
    try:
        x, y = DIRECTIONS[direction]
        result = soap("ContinuousMove", f'<Velocity><PanTilt x="{x}" y="{y}" xmlns="http://www.onvif.org/ver10/schema"/></Velocity>', schedule_stop)
        return result
    finally:
        try:
            if timer is not None:
                timer.join()
            # Repeat Stop after the move response, including timeout/error paths.
            bounded_stop()
            if stop_errors:
                raise RuntimeError("Falha ao enviar parada. Confira a câmera e tente Parar.")
        finally:
            LOCK.release()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, fmt, *args):
        pass

    def allowed_host(self):
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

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
            return self.respond(200, {"service": "camera-local-controls", "ip": HOST, "firmware": CONFIG["firmware"], "ptz": CONFIG["ptz_enabled"], "spotlight": False, "csrf": TOKEN})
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
        if self.path not in ("/api/move", "/api/stop", "/api/playback"):
            return self.respond(404, {"error": "Não encontrado."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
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
            result = stop() if self.path == "/api/stop" else move(body.get("direction"))
            self.respond(200, {"ok": True, **result})
        except BlockingIOError as exc:
            self.respond(409, {"error": str(exc)})
        except (ValueError, TypeError):
            self.respond(400, {"error": "Comando inválido."})
        except Exception:
            self.respond(502, {"error": "A câmera não confirmou o comando. Confira a conexão e use Parar se necessário."})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    server.serve_forever()
