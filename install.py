#!/usr/bin/env python3
"""Install camera-local on Linux. Passwords never enter the Git checkout."""
import argparse
import getpass
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'camera_local'))
from settings import DEFAULTS, read, validate, write

VERSION = 'v1.9.14'
ASSETS = {
    'x86_64': ('go2rtc_linux_amd64', '32d616af226bd731678ffde328b94cfb94e30339bfefc469cfb76323144615a6'),
    'aarch64': ('go2rtc_linux_arm64', '359fabade8a7a51e81a55fe6df6b0ef81764a5e1d63179577534eaaa71904b50'),
}


def build_go2rtc(config, destination):
    quote = urllib.parse.quote
    def stream(path):
        # Encoding credentials is essential for passwords containing #, @, : etc.
        return f"rtsp://{quote(config['username'], safe='')}:{quote(config['password'], safe='')}@{config['host']}:{config['rtsp_port']}{path}"
    return '\n'.join([
        'app:', '  modules: [api, ws, rtsp, mp4, webrtc]',
        'api:', f'  listen: "127.0.0.1:{config["video_port"]}"',
        '  static_dir: ' + json.dumps(str(destination / 'web')),
        '  allow_paths: ["/", "/api/streams", "/api/ws", "/api/stream.mp4"]',
        'rtsp:', '  listen: ""',  # No second RTSP listener is needed for browser playback.
        'webrtc:', f'  listen: "127.0.0.1:{config["webrtc_port"]}"',
        f'  candidates: ["127.0.0.1:{config["webrtc_port"]}"]', '  ice_servers: []',
        'streams:', '  camera: ' + json.dumps(stream(config['main_path'])),
        '  camera_leve: ' + json.dumps(stream(config['sub_path'])), '',
    ])


def install(config, destination, binary=None, desktop=True):
    config = validate(config)
    destination = destination.expanduser().resolve()
    if destination == ROOT or ROOT in destination.parents:
        raise ValueError('Install outside the Git checkout to keep credentials separate.')
    machine = platform.machine()
    if machine not in ASSETS:
        raise ValueError('Supported Linux architectures: x86_64 and aarch64.')
    name, expected = ASSETS[machine]
    if binary:
        data = Path(binary).read_bytes()
    elif (destination / 'go2rtc').exists() and hashlib.sha256((destination/'go2rtc').read_bytes()).hexdigest() == expected:
        data = (destination/'go2rtc').read_bytes()
    else:
        print(f'Baixando go2rtc {VERSION} da distribuição oficial…')
        with urllib.request.urlopen(f'https://github.com/AlexxIT/go2rtc/releases/download/{VERSION}/{name}', timeout=60) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('go2rtc SHA-256 mismatch; installation aborted.')
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination.chmod(0o700)
    if (destination/'settings.json').exists() and (destination/'abrir-camera').exists():
        subprocess.run([sys.executable, str(destination/'abrir-camera'), '--stop'], check=True, timeout=10)
    origins = {'__VIDEO_ORIGIN__': f'http://127.0.0.1:{config["video_port"]}',
               '__PANEL_ORIGIN__': f'http://127.0.0.1:{config["panel_port"]}'}
    for source in (ROOT/'camera_local').rglob('*'):
        if not source.is_file() or '__pycache__' in source.parts or source.suffix == '.pyc':
            continue
        target = destination / source.relative_to(ROOT/'camera_local')
        target.parent.mkdir(parents=True, exist_ok=True)
        text = source.read_text()
        for marker, value in origins.items():
            text = text.replace(marker, value)
        target.write_text(text)
    write(destination/'settings.json', config)
    configfile = destination/'go2rtc.yaml'
    fd = os.open(configfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(build_go2rtc(config, destination))
    (destination/'go2rtc').write_bytes(data)
    (destination/'go2rtc').chmod(0o755)
    (destination/'abrir-camera').chmod(0o755)
    if desktop:
        applications = Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))/'applications'
        applications.mkdir(parents=True, exist_ok=True)
        executable = str(destination/'abrir-camera').replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$').replace('%', '%%')
        (applications/'camera-local.desktop').write_text('[Desktop Entry]\nType=Application\nName=Câmera local\nComment=Vídeo e controles locais da câmera\nExec="'+executable+'"\nIcon=camera-video\nTerminal=false\nCategories=AudioVideo;Video;\n')
    return destination


def main():
    if sys.platform != 'linux':
        raise SystemExit('Este instalador oferece suporte inicial a Linux. Windows/macOS ainda não são suportados.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, help='Existing private JSON configuration (outside the checkout)')
    parser.add_argument('--install-dir', type=Path, default=Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))/'camera-local')
    parser.add_argument('--go2rtc', type=Path, help='Use a local binary; the pinned SHA-256 is still verified')
    parser.add_argument('--no-desktop', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    if args.config:
        config = read(args.config)
    elif (args.install_dir/'settings.json').exists():
        config = read(args.install_dir/'settings.json')
        print('Mantendo a configuração privada existente.')
    else:
        config = dict(DEFAULTS)
        config['host'] = input('IP local da câmera: ').strip()
        config['username'] = input('Usuário RTSP [admin]: ').strip() or 'admin'
        config['password'] = getpass.getpass('Senha RTSP/NVR (não será exibida): ')
        config['ptz_enabled'] = input('Habilitar o perfil de movimento Yoosee? [s/N]: ').strip().lower() == 's'
    destination = install(config, args.install_dir, args.go2rtc, not args.no_desktop)
    print(f'Instalado em {destination}\nAbra “Câmera local” no menu de aplicativos ou execute:\n{destination / "abrir-camera"}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
