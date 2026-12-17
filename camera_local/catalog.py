"""Versioned multi-camera configuration; no secrets are exposed by public()."""
import copy
import re
import uuid
from settings import DEFAULTS, validate as validate_legacy

PORTS = ('panel_port', 'video_port', 'webrtc_port')
FIELDS = set(DEFAULTS) - set(PORTS)
MAX_CAMERAS = 16


def yoosee_identity(value):
    if value is None or value == '':
        return ''
    if not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]{0,19}', value) or int(value) > 0xffffffffffffffff:
        raise ValueError('Identificador Yoosee inválido.')
    return value


def valid_mac(value):
    return (isinstance(value, str) and re.fullmatch(r'[0-9a-f][02468ace](?::[0-9a-f]{2}){5}', value)
            and value != '00:00:00:00:00:00')


def identity_conflict(camera, found):
    return any(camera.get(k) and found.get(k) and camera[k] != found[k]
               for k in ('identity', 'yoosee_id'))


def identity_matches(camera, found):
    return not identity_conflict(camera, found) and any(
        camera.get(k) and camera[k] == found.get(k) for k in ('identity', 'yoosee_id'))


def identity(value):
    if not value:
        return ''
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError('Identificador ONVIF inválido.')
    return 'urn:uuid:' + str(uuid.UUID(value.removeprefix('urn:uuid:')))


def normalize(raw):
    if not isinstance(raw, dict):
        raise ValueError('Configuração inválida.')
    if 'cameras' not in raw:
        legacy = validate_legacy(raw)
        raw = {**{k: legacy[k] for k in PORTS}, 'version': 2,
               'cameras': [{**{k: legacy[k] for k in FIELDS}, 'id': 'camera',
                            'name': 'Minha câmera', 'identity': ''}]}
    allowed = {'version', 'cameras', 'discovery_interface', 'auto_discovery', 'auto_rebind', *PORTS}
    if set(raw) - allowed or type(raw.get('version')) is not int or raw.get('version') not in (2, 3):
        raise ValueError('Versão ou campos de configuração inválidos.')
    result = {'version': 3, **{k: raw.get(k, DEFAULTS[k]) for k in PORTS},
              'auto_rebind': raw.get('auto_rebind', False),
              'auto_discovery': raw.get('auto_discovery', False),
              'discovery_interface': raw.get('discovery_interface', ''), 'cameras': []}
    ports = [result[k] for k in PORTS]
    if any(type(p) is not int or not 1 <= p <= 65535 for p in ports) or len(set(ports)) != 3:
        raise ValueError('Escolha portas locais válidas e distintas.')
    if type(result['auto_discovery']) is not bool or type(result['auto_rebind']) is not bool:
        raise ValueError('Opção de busca inválida.')
    if not isinstance(result['discovery_interface'], str) or not re.fullmatch(r'[\w.:-]{0,15}', result['discovery_interface']):
        raise ValueError('Interface de rede inválida.')
    if result['auto_discovery'] and not result['discovery_interface']:
        raise ValueError('Escolha a rede para a busca automática.')
    if not isinstance(raw['cameras'], list) or len(raw['cameras']) > MAX_CAMERAS:
        raise ValueError('São permitidas até 16 câmeras.')
    ids, identities, yoosee_ids, addresses, streams = set(), set(), set(), set(), set()
    for item in raw['cameras']:
        if not isinstance(item, dict) or set(item) - (FIELDS | {'id', 'name', 'identity', 'yoosee_id', 'mac'}):
            raise ValueError('Campos da câmera inválidos.')
        camera_id, name = item.get('id'), item.get('name')
        if not isinstance(camera_id, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,39}', camera_id) or camera_id in ids:
            raise ValueError('Identificador interno inválido ou repetido.')
        if not isinstance(name, str) or not name.strip() or len(name) > 80 or any(ord(c) < 32 for c in name):
            raise ValueError('Informe um nome de até 80 caracteres.')
        camera = validate_legacy({k: v for k, v in item.items() if k in FIELDS})
        camera = {k: camera[k] for k in FIELDS}
        camera.update(id=camera_id, name=name.strip(), identity=identity(item.get('identity', '')))
        camera['yoosee_id'] = yoosee_identity(item.get('yoosee_id', ''))
        if 'mac' in item:
            if not camera['yoosee_id'] or not valid_mac(item['mac']):
                raise ValueError('MAC da câmera inválido.')
            camera['mac'] = item['mac']
        names = {camera_id, camera_id + '_leve'}
        if streams & names:
            raise ValueError('Nomes internos de fluxos em conflito.')
        streams.update(names)
        address = (camera['host'], camera['rtsp_port'])
        if (address in addresses or (camera['identity'] and camera['identity'] in identities)
                or (camera['yoosee_id'] and camera['yoosee_id'] in yoosee_ids)):
            raise ValueError('Esta câmera já está cadastrada.')
        addresses.add(address); ids.add(camera_id)
        if camera['identity']:
            identities.add(camera['identity'])
        if camera['yoosee_id']:
            yoosee_ids.add(camera['yoosee_id'])
        result['cameras'].append(camera)
    return result


def empty():
    return normalize({'version': 2, 'cameras': []})


def public(config):
    result = copy.deepcopy(config)
    for camera in result['cameras']:
        camera.pop('password', None)
        camera.pop('mac', None)
    return result
