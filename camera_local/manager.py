"""Catalog mutations, explicit rebinding and discovery suggestions."""
import copy
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time

import discovery
from catalog import normalize, public, FIELDS
from onvif import Controller
from settings import read, write, DEFAULTS
from stream_config import write_go2rtc


class Manager:
    def __init__(self, path, apply=None):
        self.path = Path(path)
        self.config = normalize(read(path))
        self.controllers = {c['id']: Controller(c) for c in self.config['cameras']}
        self.lock = threading.RLock()
        self.scan_lock = threading.Lock()
        self.revision = 0
        self.results = {}
        self.scan_time = 0
        self.scan_error = ''
        self.apply = apply or self.restart_video

    def view(self):
        with self.lock:
            config = public(self.config)
            config.update(revision=self.revision, networks=discovery.interfaces(),
                          discovered=list(self.results.values()), discovery_error=self.scan_error)
            return config

    def camera(self, camera_id):
        for camera in self.config['cameras']:
            if camera['id'] == camera_id:
                return camera
        raise ValueError('Câmera não encontrada. Atualize a lista.')

    def restart_video(self):
        # No camera URLs or passwords in subprocess arguments or responses.
        subprocess.run([sys.executable, str(self.path.parent/'abrir-camera'), '--restart-video'],
                       cwd=self.path.parent, check=True, timeout=20,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def persist(self, config, restart=True):
        config = normalize(config)
        old = self.config
        try:
            write(self.path, config)
            write_go2rtc(config, self.path.parent)
        except OSError:
            write(self.path, old)
            write_go2rtc(old, self.path.parent)
            raise
        self.config = config
        self.controllers = {c['id']: Controller(c) for c in config['cameras']}
        self.revision += 1
        warning = ''
        try:
            if restart:
                self.apply()
        except (OSError, subprocess.SubprocessError):
            warning = 'Configuração salva. Não foi possível reiniciar o vídeo; abra novamente pelo atalho.'
        return {'ok': True, 'warning': warning, 'catalog': self.view()}

    def change(self, action, body):
        with self.lock:
            if body.get('revision') != self.revision:
                raise BlockingIOError('A configuração mudou em outra janela. Atualize a lista antes de salvar.')
            config = copy.deepcopy(self.config)
            camera_id = body.get('id')
            current = self.camera(camera_id) if camera_id else None
            if action == 'save':
                fields = body.get('camera')
                if not isinstance(fields, dict) or set(fields) - ((FIELDS - {'host'}) | {'name', 'host'}):
                    raise ValueError('Configuração de câmera inválida.')
                camera = dict(current) if current else {k: DEFAULTS[k] for k in FIELDS}
                if current and fields.get('host', current['host']) != current['host']:
                    raise ValueError('Use Atualizar endereço para trocar o IP e confirmar o destino da senha.')
                camera.update(fields)
                if current and not fields.get('password'):
                    camera['password'] = current['password']
                if not current:
                    camera.update(id='cam_' + secrets.token_hex(6), identity='')
                    camera['ptz_enabled'] = fields.get('ptz_enabled', False)
                    if body.get('discovery_id'):
                        result = self.result(body['discovery_id'])
                        camera.update(host=result['host'], onvif_port=result['onvif_port'], identity=result['identity'])
                if body.get('confirm_credentials') is not True:
                    raise ValueError('Confirme o envio das credenciais à câmera informada.')
                if current:
                    config['cameras'] = [camera if c['id'] == camera_id else c for c in config['cameras']]
                else:
                    config['cameras'].append(camera)
            elif action == 'remove':
                if not current or body.get('confirm_remove') is not True:
                    raise ValueError('Confirme a remoção da câmera.')
                config['cameras'] = [c for c in config['cameras'] if c['id'] != camera_id]
            elif action == 'rebind':
                if not current or body.get('confirm_credentials') is not True:
                    raise ValueError('Confirme o novo destino das credenciais.')
                result = self.result(body.get('discovery_id')) if body.get('discovery_id') else None
                if result:
                    if current['identity'] and result['identity'] != current['identity']:
                        raise ValueError('Identificador diferente. Cadastre o aparelho separadamente.')
                    new_host, epr, port = result['host'], result['identity'], result['onvif_port']
                else:
                    new_host, epr, port = body.get('host'), '', current['onvif_port']
                    # A manual change cannot retain an identity that has not been observed there.
                for camera in config['cameras']:
                    if camera['id'] == camera_id:
                        camera.update(host=new_host, identity=epr, onvif_port=port)
            elif action == 'preferences':
                config.update(auto_discovery=body.get('auto_discovery'), discovery_interface=body.get('interface'))
            else:
                raise ValueError('Ação inválida.')
            result = self.persist(config, restart=action != 'preferences')
            if action == 'save':
                result['camera_id'] = camera['id']
            elif action == 'rebind':
                result['camera_id'] = camera_id
            return result

    def result(self, result_id):
        result = self.results.get(result_id)
        if not result or time.monotonic() - self.scan_time > 120:
            raise ValueError('Resultado expirado. Busque novamente antes de confirmar.')
        if result.get('ambiguous'):
            raise ValueError('Mais de um aparelho anunciou essa identidade. Use cadastro manual e confira o dispositivo.')
        return result

    def scan(self, interface):
        if not self.scan_lock.acquire(blocking=False):
            raise BlockingIOError('Uma busca já está em andamento.')
        try:
            if self.scan_time and time.monotonic() - self.scan_time < 10:
                raise BlockingIOError('Aguarde dez segundos entre buscas.')
            with self.lock:
                self.scan_time = time.monotonic()
                self.results = {}
            results = discovery.discover(interface)
            with self.lock:
                identities = [r['identity'] for r in results if r['identity']]
                self.results = {}
                for r in results:
                    key = secrets.token_urlsafe(16)
                    matches = [c['id'] for c in self.config['cameras'] if c['identity'] and c['identity'] == r['identity']]
                    self.results[key] = {**r, 'discovery_id': key, 'matches': matches,
                                         'ambiguous': bool(r['identity'] and identities.count(r['identity']) > 1)}
                self.scan_error = ''
                return self.view()
        finally:
            self.scan_lock.release()

    def background(self):
        while True:
            time.sleep(60)
            with self.lock:
                enabled, interface = self.config['auto_discovery'], self.config['discovery_interface']
            if enabled:
                try:
                    self.scan(interface)
                except Exception:
                    with self.lock:
                        self.scan_error = 'Busca automática indisponível. Confira a interface de rede.'
