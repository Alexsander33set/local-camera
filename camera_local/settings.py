"""Runtime settings are deliberately kept outside the Git checkout."""
import ipaddress
import json
import os
import re
import tempfile
from pathlib import Path

DEFAULTS = {
    'host': '', 'username': 'admin', 'password': '',
    'rtsp_port': 554, 'onvif_port': 5000,
    'main_path': '/onvif1', 'sub_path': '/onvif2',
    'ptz_enabled': True, 'ptz_path': '/onvif/deviceio_service',
    'profile': 'IPCProfilesToken1', 'step_seconds': 0.8,
    'firmware': 'Não informado', 'panel_port': 1985,
    'video_port': 1984, 'webrtc_port': 8555,
}

def validate(raw):
    if not isinstance(raw, dict):
        raise ValueError('Invalid settings object.')
    if 'cameras' in raw:
        from catalog import normalize
        return normalize(raw)
    unknown = set(raw) - set(DEFAULTS)
    if unknown:
        raise ValueError('Unknown configuration fields: ' + ', '.join(sorted(unknown)))
    config = {**DEFAULTS, **raw}
    address = ipaddress.ip_address(config['host'])
    if address.version != 4 or not any(address in ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('Use the private IPv4 address of a camera on your LAN.')
    if not isinstance(config['username'], str) or not config['username'] or not isinstance(config['password'], str) or not config['password']:
        raise ValueError('Camera username and RTSP password are required.')
    if not isinstance(config['profile'], str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', config['profile']):
        raise ValueError('Invalid ONVIF profile token.')
    for field in ('username', 'password'):
        if len(config[field]) > 256 or any(ord(c) < 32 for c in config[field]):
            raise ValueError('Invalid credentials.')
    for field in ('rtsp_port', 'onvif_port', 'panel_port', 'video_port', 'webrtc_port'):
        if type(config[field]) is not int or not 1 <= config[field] <= 65535:
            raise ValueError('Invalid port: ' + field)
    if len({config[k] for k in ('panel_port', 'video_port', 'webrtc_port')}) != 3:
        raise ValueError('Local service ports must be different.')
    for field in ('main_path', 'sub_path', 'ptz_path'):
        value = config[field]
        if not isinstance(value, str) or not value.startswith('/') or len(value) > 512 or any(ord(c) < 32 or c in '#\\' for c in value):
            raise ValueError('Invalid camera path: ' + field)
    if type(config['step_seconds']) not in (int, float) or not 0.1 <= config['step_seconds'] <= 1.0:
        raise ValueError('Movement duration must be between 0.1 and 1 second.')
    if type(config['ptz_enabled']) is not bool:
        raise ValueError('ptz_enabled must be boolean.')
    if not isinstance(config['firmware'], str) or len(config['firmware']) > 80:
        raise ValueError('Invalid firmware label.')
    return config


def read(path=None):
    path = Path(path or os.environ.get('CAMERA_LOCAL_CONFIG', Path(__file__).with_name('settings.json')))
    return validate(json.loads(path.read_text(encoding='utf-8')))


def write(path, config):
    path = Path(path)
    config = validate(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.settings-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(config, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
