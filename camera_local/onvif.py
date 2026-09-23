#!/usr/bin/env python3
"""Local camera controls; ONVIF commands are bounded, never queued."""
import base64
import datetime
import hashlib
import os
import http.client
import threading
import xml.etree.ElementTree as ET

from xml.sax.saxutils import escape
PTZ = "http://www.onvif.org/ver20/ptz/wsdl"
DIRECTIONS = {"left": (-0.5, 0), "right": (0.5, 0), "up": (0, 0.5), "down": (0, -0.5)}

class Controller:
    def __init__(self, config):
        self.config = dict(config)
        self.lock = threading.Lock()

    def soap(self, operation, inner, after_send=None):
        username, profile = self.config['username'], self.config['profile']
        nonce = os.urandom(16)
        created = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + self.config['password'].encode()).digest()).decode()
        security = (f'<s:Header><Security s:mustUnderstand="1" xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">'
                    f'<UsernameToken><Username>{escape(username)}</Username>'
                    f'<Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">{digest}</Password>'
                    f'<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">{base64.b64encode(nonce).decode()}</Nonce>'
                    f'<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">{created}</Created></UsernameToken></Security></s:Header>')
        payload = (f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
                   f'{security}<s:Body><{operation} xmlns="{PTZ}"><ProfileToken>{profile}</ProfileToken>'
                   f'{inner}</{operation}></s:Body></s:Envelope>').encode()
        conn = http.client.HTTPConnection(self.config['host'], self.config['onvif_port'], timeout=1.5)
        try:
            conn.request("POST", self.config['ptz_path'], body=payload,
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


    def stop(self):
        return self.soap("Stop", "<PanTilt>true</PanTilt><Zoom>true</Zoom>")


    def move(self, direction):
        if not self.config["ptz_enabled"]:
            raise ValueError("Movimento desativado nesta configuração.")
        if direction not in DIRECTIONS:
            raise ValueError("Direção inválida.")
        if not self.lock.acquire(blocking=False):
            raise BlockingIOError("Aguarde o movimento terminar.")
        timer = None
        stop_errors = []
        def bounded_stop():
            try:
                self.stop()
            except Exception:
                stop_errors.append(True)
        def schedule_stop():
            nonlocal timer
            timer = threading.Timer(self.config["step_seconds"], bounded_stop)
            timer.daemon = True
            timer.start()
        try:
            x, y = DIRECTIONS[direction]
            result = self.soap("ContinuousMove", f'<Velocity><PanTilt x="{x}" y="{y}" xmlns="http://www.onvif.org/ver10/schema"/></Velocity>', schedule_stop)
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
                self.lock.release()
