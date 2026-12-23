"""Catalog mutations, explicit rebinding and discovery suggestions."""
import copy
import ipaddress
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time

import discovery
from catalog import normalize, public, FIELDS, identity_conflict, identity_matches
from onvif import Controller
from yoosee_control import Client as YooseeClient, load_pairings
from yoosee_sd import list_calendar, list_page, list_timeline
from yoosee_talk import TalkService
from yoosee_audio import available as audio_available
from recordings import Recordings
from sd_export import export_tools
from settings import read, write, DEFAULTS
from stream_config import write_go2rtc


class Manager:
    def __init__(self, path, apply=None, observer=None):
        self.path = Path(path)
        self.config = normalize(read(path))
        self.controllers = {c['id']: Controller(c) for c in self.config['cameras']}
        self.lock = threading.RLock()
        self.scan_lock = threading.Lock()
        self.light_lock = threading.Lock()
        self.talk_service = TalkService()
        self.recordings = Recordings(self.path.parent / "recordings-cache")
        self.revision = 0
        self.results = {}
        self.scan_time = 0
        self.scan_macs = {}
        self.scan_interface = ''
        self.scan_error = ''
        self.apply = apply or self.restart_video
        self.observer = observer or (lambda event, data: None)
        self.playback_progress = {}
        self.last_auto_scan = 0

    def observe(self, event, **data):
        try:
            self.observer(event, data)
        except OSError:
            pass

    def note_playback(self, camera_id, stats):
        with self.lock:
            if camera_id not in self.controllers:
                return
            point = (stats.get('time'), stats.get('decoded'))
            previous = self.playback_progress.get(camera_id)
            if stats.get('ready', 0) >= 2 and not stats.get('paused', True) and previous and point != previous[0]:
                self.playback_progress[camera_id] = (point, time.monotonic())
            else:
                self.playback_progress[camera_id] = (point, previous[1] if previous else 0)

    def discovery_interface(self, networks):
        if self.config['discovery_interface']:
            return self.config['discovery_interface']
        hosts = [ipaddress.ip_address(c['host']) for c in self.config['cameras']]
        choices = [n['name'] for n in networks if not hosts or any(
            host in ipaddress.ip_network(n['network']) for host in hosts)]
        return choices[0] if len(choices) == 1 else ''

    def automatic_scan(self):
        with self.lock:
            now = time.monotonic()
            if not self.config['auto_discovery'] or not self.config['cameras']:
                return
            if any(now - last < 90 for point, last in self.playback_progress.values()):
                self.observe('discovery_skipped', reason='playing')
                return
            if self.last_auto_scan and now - self.last_auto_scan < 300:
                self.observe('discovery_skipped', reason='cooldown')
                return
            interface = self.discovery_interface(discovery.interfaces())
            if not interface:
                return
            self.last_auto_scan = now
        self.scan(interface, automatic=True)

    def view(self):
        with self.lock:
            config = public(self.config)
            pairings = load_pairings(self.path.parent/'yoosee-pairings.json')
            export_available = export_tools() is not None
            for camera in config['cameras']:
                camera['spotlight_paired'] = camera.get('yoosee_id', '') in pairings
                camera['yoosee_paired'] = camera['spotlight_paired']
                camera['sd_export_available'] = camera['yoosee_paired'] and export_available
                camera['talk_available'] = camera['yoosee_paired'] and audio_available()
            try:
                networks = discovery.interfaces()
            except (OSError, ValueError):
                networks = []
                config['network_error'] = 'Não foi possível listar as redes. Confira as permissões e tente novamente ou informe o IP manualmente.'
            config.update(revision=self.revision, networks=networks, discovery_interface=self.discovery_interface(networks) if networks else '',
                          discovered=list(self.results.values()) if time.monotonic() - self.scan_time <= 120 else [],
                          discovery_error=self.scan_error)
            return config

    def spotlight(self, body):
        if body.get('action') not in ('status', 'set'):
            raise ValueError('Comando de luz inválido.')
        if body['action'] == 'set' and type(body.get('enabled')) is not bool:
            raise ValueError('Estado de luz inválido.')
        if not self.light_lock.acquire(blocking=False):
            raise BlockingIOError('Aguarde a confirmação da luz em andamento.')
        try:
            with self.lock:
                camera = copy.deepcopy(self.camera(body.get('id')))
                profile = load_pairings(self.path.parent/'yoosee-pairings.json').get(camera.get('yoosee_id', ''))
            if profile is None:
                raise ValueError('O controle de luz ainda não foi vinculado a esta câmera.')
            with YooseeClient(camera, profile) as client:
                enabled = client.set_light(body['enabled']) if body['action'] == 'set' else client.light_status()
            return {'ok': True, 'id': camera['id'], 'enabled': enabled}
        finally:
            self.light_lock.release()

    def camera(self, camera_id):
        for camera in self.config['cameras']:
            if camera['id'] == camera_id:
                return camera
        raise ValueError('Câmera não encontrada. Atualize a lista.')

    def sd_list(self, body):
        if body.get('kind') not in ('dates', 'files', 'timeline', 'calendar'):
            raise ValueError('Consulta SD inválida.')
        if not self.light_lock.acquire(blocking=False):
            raise BlockingIOError('Aguarde a consulta da câmera em andamento.')
        try:
            with self.lock:
                camera = copy.deepcopy(self.camera(body.get('id')))
                profile = load_pairings(self.path.parent/'yoosee-pairings.json').get(camera.get('yoosee_id', ''))
            if profile is None:
                raise ValueError('A câmera ainda não tem vínculo Yoosee local.')
            with YooseeClient(camera, profile) as client:
                if body['kind'] == 'calendar':
                    result = list_calendar(client, body.get('day_starts'))
                elif body['kind'] == 'timeline':
                    result = list_timeline(client, body.get('start_ms'), body.get('end_ms'))
                else:
                    result = list_page(client, body.get('start_ms'), body.get('end_ms'),
                                       body.get('page', 0), body['kind'] == 'dates')
            if body['kind'] == 'files':
                result['entries'] = self.recordings.remember(camera, result['entries'])
            return {'ok': True, 'id': camera['id'], **result}
        finally:
            self.light_lock.release()

    def sd_media(self, body):
        action = body.get('action')
        if action not in ('start', 'export'):
            return self.recordings.action(body)
        with self.lock:
            camera = copy.deepcopy(self.camera(body.get('id')))
            profile = load_pairings(self.path.parent/'yoosee-pairings.json').get(camera.get('yoosee_id', ''))
            if profile is None:
                raise ValueError('A câmera ainda não tem vínculo Yoosee local.')
            if action == 'export':
                return self.recordings.start_export(camera, profile, body.get('start_ms'), body.get('end_ms'), self.light_lock)
            return self.recordings.start(camera, profile, body.get('recording_id'))

    def talk(self, body):
        if body.get('action') != 'start':
            return self.talk_service.action(body)
        with self.lock:
            camera = copy.deepcopy(self.camera(body.get('id')))
            profile = load_pairings(self.path.parent/'yoosee-pairings.json').get(camera.get('yoosee_id', ''))
            if profile is None or not audio_available():
                raise ValueError('O interfone ainda não está disponível para esta câmera.')
            return self.talk_service.start(camera, profile)

    def restart_video(self):
        # No camera URLs or passwords in subprocess arguments or responses.
        subprocess.run([sys.executable, str(self.path.parent/'abrir-camera'), '--restart-video'],
                       cwd=self.path.parent, check=True, timeout=20,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def persist(self, config, restart=True):
        config = normalize(config)
        self.talk_service.cancel()
        self.recordings.reset()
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
                    camera.update(id='cam_' + secrets.token_hex(6), identity='', yoosee_id='')
                    camera['ptz_enabled'] = fields.get('ptz_enabled', False)
                    if body.get('discovery_id'):
                        result = self.result(body['discovery_id'])
                        if config['auto_discovery'] and not config['discovery_interface']:
                            config['discovery_interface'] = self.scan_interface
                        camera.update(host=result['host'], onvif_port=result.get('onvif_port', camera['onvif_port']),
                                      rtsp_port=result.get('rtsp_port', camera['rtsp_port']), identity=result['identity'],
                                      yoosee_id=result.get('yoosee_id', ''))
                if not current and camera.get('yoosee_id') and camera['host'] in self.scan_macs:
                    camera['mac'] = self.scan_macs[camera['host']]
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
                    if identity_conflict(current, result):
                        raise ValueError('Identificador diferente. Cadastre o aparelho separadamente.')
                    new_host, epr, port = result['host'], result['identity'], result.get('onvif_port', current['onvif_port'])
                else:
                    new_host, epr, port = body.get('host'), '', current['onvif_port']
                    # A manual change cannot retain an identity that has not been observed there.
                for camera in config['cameras']:
                    if camera['id'] == camera_id:
                        camera.update(host=new_host, identity=epr, onvif_port=port,
                                      yoosee_id=result.get('yoosee_id', '') if result else '')
                        camera.pop('mac', None)
                        if camera['yoosee_id'] and new_host in self.scan_macs:
                            camera['mac'] = self.scan_macs[new_host]
                        if result and 'rtsp_port' in result:
                            camera['rtsp_port'] = result['rtsp_port']
            elif action == 'preferences':
                if body.get('auto_discovery') and not body.get('interface'):
                    raise ValueError('Escolha a rede para a busca automática.')
                config.update(auto_discovery=body.get('auto_discovery'), discovery_interface=body.get('interface'),
                              auto_rebind=body.get('auto_rebind', False))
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

    def reconcile_addresses(self):
        config = copy.deepcopy(self.config)
        cameras = {c['id']: c for c in config['cameras']}
        moves = {}
        for found in self.results.values():
            host = found['host']
            mac = self.scan_macs.get(host)
            if not mac or found['ambiguous'] or len(found['matches']) != 1 or not found.get('yoosee_id'):
                continue
            camera = cameras[found['matches'][0]]
            if (camera['yoosee_id'] != found['yoosee_id'] or found.get('rtsp_port') != camera['rtsp_port']
                    or any(c.get('mac') == mac and c['id'] != camera['id'] for c in cameras.values())):
                continue
            if host == camera['host'] and not camera.get('mac'):
                camera['mac'] = mac
            elif host != camera['host'] and camera.get('mac') == mac:
                moves[camera['id']] = host

        # Apply swaps together, but never move onto a camera that stays put.
        while moves:
            occupied = {c['host'] for c in cameras.values() if c['id'] not in moves}
            allowed = {key: host for key, host in moves.items() if host not in occupied}
            if allowed == moves:
                break
            moves = allowed
        if moves:
            for key, host in moves.items():
                cameras[key]['host'] = host
            result = self.persist(config)
            return dict(result['catalog'], updated_addresses=moves, discovery_error=result['warning'])
        if config != self.config:
            write(self.path, config)
            self.config = config
        return self.view()

    def scan(self, interface, include_rtsp=True, automatic=False):
        if not self.scan_lock.acquire(blocking=False):
            raise BlockingIOError('Uma busca já está em andamento.')
        try:
            if self.scan_time and time.monotonic() - self.scan_time < 10:
                raise BlockingIOError('Aguarde dez segundos entre buscas.')
            with self.lock:
                revision = self.revision
                previous = dict(self.results)
                ports = tuple(dict.fromkeys([554] + [c['rtsp_port'] for c in self.config['cameras']]))[:2]
                recovery_ports = {}
                if automatic and self.config['auto_discovery'] and self.config['auto_rebind']:
                    recovery_ports = {c['yoosee_id']: c['rtsp_port'] for c in self.config['cameras'] if c['yoosee_id']}
            started = time.monotonic()
            self.observe('discovery_start', rtsp=include_rtsp)
            try:
                results = discovery.discover(interface, include_rtsp=include_rtsp, rtsp_ports=ports,
                                             recovery_ports=recovery_ports)
            except Exception:
                with self.lock:
                    self.scan_time = time.monotonic()
                    self.results = {}
                self.observe('discovery_failed', duration_ms=round((time.monotonic() - started) * 1000))
                raise
            macs = discovery.reachable_macs(interface) if any(r.get('yoosee_id') for r in results) else {}
            with self.lock:
                self.scan_interface = interface
                self.scan_macs = {r['host']: macs[r['host']] for r in results if r['host'] in macs
                                  and list(macs.values()).count(macs[r['host']]) == 1}
                identifiers = {field: [r[field] for r in results if r.get(field)]
                               for field in ('identity', 'yoosee_id')}
                self.results = {}
                for r in results:
                    # A periodic refresh must not invalidate an unchanged destination.
                    key = next((key for key, old in previous.items()
                                if {k: v for k, v in old.items() if k not in ('discovery_id', 'matches', 'ambiguous')} == r),
                               None) or secrets.token_urlsafe(16)
                    ambiguous = bool(r.get('identity_conflict') or r.get('duplicate_identity') or any(
                        r.get(field) and identifiers[field].count(r[field]) > 1 for field in identifiers))
                    matches = [c['id'] for c in self.config['cameras'] if not ambiguous and identity_matches(c, r)]
                    self.results[key] = {**r, 'discovery_id': key, 'matches': matches,
                                         'ambiguous': ambiguous}
                self.scan_time = time.monotonic()
                self.scan_error = ''
                self.observe('discovery_end', count=len(results), duration_ms=round((time.monotonic() - started) * 1000))
                if (automatic and self.revision == revision and self.config['auto_discovery']
                        and self.config['auto_rebind'] and interface == self.discovery_interface(discovery.interfaces())):
                    return self.reconcile_addresses()
                return self.view()
        finally:
            self.scan_lock.release()

    def background(self):
        while True:
            time.sleep(60)
            try:
                self.recordings.cleanup()
                self.automatic_scan()
            except Exception:
                with self.lock:
                    self.scan_error = 'Busca automática indisponível. Confira a interface de rede.'
