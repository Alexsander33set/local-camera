#!/usr/bin/env python3
"""Install camera-local on Linux. Passwords never enter the Git checkout."""
import argparse
import getpass
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile

if sys.version_info < (3, 10):
    raise SystemExit("Python 3.10 ou superior é necessário. Consulte README.md.")
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'camera_local'))
from settings import DEFAULTS, read, validate, write

GO2RTC_VERSION = 'v1.9.14'
ASSETS = {
    'x86_64': ('go2rtc_linux_amd64', '32d616af226bd731678ffde328b94cfb94e30339bfefc469cfb76323144615a6'),
    'aarch64': ('go2rtc_linux_arm64', '359fabade8a7a51e81a55fe6df6b0ef81764a5e1d63179577534eaaa71904b50'),
}


from stream_config import build_go2rtc
from catalog import normalize, empty


def read_app_version():
    version = (ROOT/'VERSION').read_text().strip()
    if not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', version):
        raise ValueError('VERSION precisa conter uma versão no formato X.Y.Z.')
    return version


def go2rtc_binary(machine, local=None):
    if machine not in ASSETS:
        raise ValueError('Supported Linux architectures: x86_64 and aarch64.')
    name, expected = ASSETS[machine]
    if local is not None:
        data = Path(local).read_bytes()
    else:
        print(f'Baixando go2rtc {GO2RTC_VERSION} da distribuição oficial…', file=sys.stderr)
        with urllib.request.urlopen(f'https://github.com/AlexxIT/go2rtc/releases/download/{GO2RTC_VERSION}/{name}', timeout=60) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('go2rtc SHA-256 mismatch; installation aborted.')
    return data


def stage_runtime(stage, config, *, windows=False):
    origins = {'__VIDEO_ORIGIN__': f'http://127.0.0.1:{config["video_port"]}',
               '__PANEL_ORIGIN__': f'http://127.0.0.1:{config["panel_port"]}'}
    manifest = json.loads((ROOT/'runtime-files.json').read_text())
    asset_version = hashlib.sha256(b''.join((ROOT/'camera_local'/name).read_bytes() for name in manifest)).hexdigest()[:16]
    for relative in manifest:
        source = ROOT/'camera_local'/relative
        target = stage/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        text = source.read_text()
        if source.suffix in ('.js', '.html'):
            text = text.replace('__ASSET_VERSION__', asset_version)
            if windows and ('__PANEL_ORIGIN__' in text or '__VIDEO_ORIGIN__' in text):
                template = stage/'templates'/relative
                template.parent.mkdir(parents=True, exist_ok=True)
                template.write_text(text, encoding='utf-8')
            for marker, value in origins.items():
                text = text.replace(marker, value)
        if not windows and relative == 'abrir-camera':
            # Use the interpreter validated during installation, even without shell PATH customizations.
            text = '#!' + sys.executable + '\n' + text.split('\n', 1)[1]
        target.write_text(text)


def install(config, destination, binary=None, desktop=True, autostart=None):
    config = normalize(config)
    destination = destination.expanduser().absolute()
    if destination.is_symlink():
        raise ValueError('Installation directory must not be a symlink.')
    destination = destination.resolve()
    if destination == ROOT or ROOT in destination.parents:
        raise ValueError('Install outside the Git checkout to keep credentials separate.')
    if destination.exists() and any(destination.iterdir()):
        if not all((destination/name).is_file() for name in ('settings.json', 'abrir-camera', 'go2rtc.yaml')):
            raise ValueError('Destination is not an existing camera-local installation; choose an empty directory.')
    if desktop or autostart:
        desktop_entry(destination)  # Validate before downloading or modifying anything.
    for relative in json.loads((ROOT/'runtime-files.json').read_text()):
        if Path(relative).is_absolute() or '..' in Path(relative).parts:
            raise ValueError('Invalid runtime manifest path.')
        for parent in (destination/relative).parents:
            if parent == destination:
                break
            if parent.is_symlink():
                raise ValueError('Installation subdirectories must not be symlinks.')
    machine = platform.machine()
    if machine not in ASSETS:
        raise ValueError('Supported Linux architectures: x86_64 and aarch64.')
    cached = destination/'go2rtc'
    bundled = ROOT/'go2rtc'
    if binary is None:
        if cached.is_file() and hashlib.sha256(cached.read_bytes()).hexdigest() == ASSETS[machine][1]:
            binary = cached
        elif bundled.is_file():
            binary = bundled
    data = go2rtc_binary(machine, binary)
    version = read_app_version()
    # Build the entire payload before stopping the existing installation.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.camera-local-stage-', dir=destination.parent) as tmp:
        stage = Path(tmp)
        stage_runtime(stage, config)
        write(stage/'settings.json', config)
        (stage/'VERSION').write_text(version + '\n')
        write_private(stage/'go2rtc.yaml', build_go2rtc(config, destination))
        (stage/'go2rtc').write_bytes(data)
        (stage/'go2rtc').chmod(0o755)
        (stage/'abrir-camera').chmod(0o755)
        if (destination/'abrir-camera').exists():
            subprocess.run([sys.executable, str(destination/'abrir-camera'), '--stop'], check=True, timeout=20)
        destination.mkdir(exist_ok=True, mode=0o700)
        destination.chmod(0o700)
        # Rename individual files atomically: never truncate a running executable.
        for source in sorted(stage.rglob('*')):
            if source.is_file():
                target = destination/source.relative_to(stage)
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.parent.is_symlink():
                    raise ValueError('Installation subdirectories must not be symlinks.')
                os.replace(source, target)
    if desktop:
        applications = Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))/'applications'
        applications.mkdir(parents=True, exist_ok=True)
        write_private(applications/'camera-local.desktop', desktop_entry(destination))
    if autostart is not None:
        entry = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))/'autostart/camera-local.desktop'
        if autostart:
            entry.parent.mkdir(parents=True, exist_ok=True)
            write_private(entry, desktop_entry(destination, background=True))
        else:
            entry.unlink(missing_ok=True)
    return destination


def write_private(path, text):
    # A temporary sibling avoids following an existing file symlink.
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(text)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def desktop_entry(destination, background=False):
    executable = str(destination/'abrir-camera')
    if any(ord(c) < 32 for c in executable) or '=' in executable:
        raise ValueError('Desktop installation path must not contain control characters or =.')
    # Exec quoting is decoded after desktop string escaping (freedesktop spec).
    executable = ''.join('\\' + c if c in '\\"`$' else c for c in executable)
    executable = executable.replace('\\', '\\\\').replace('%', '%%')
    command = '"' + executable + '"' + (' --serve-only' if background else '')
    icon = str(destination/'marca.svg').replace('\\', '\\\\')
    return ('[Desktop Entry]\nType=Application\nName=Câmera local\n'
            'Comment=Vídeo e controles locais da câmera\nExec=' + command +
            '\nIcon=' + icon + '\nTerminal=false\nCategories=AudioVideo;Video;\n')


def main():
    if sys.platform != 'linux':
        raise SystemExit('Este instalador oferece suporte inicial a Linux. Windows/macOS ainda não são suportados.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version=f'Câmera local {read_app_version()}')
    parser.add_argument('--config', type=Path, help='Existing private JSON configuration (outside the checkout)')
    parser.add_argument('--install-dir', type=Path, default=Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))/'camera-local')
    parser.add_argument('--go2rtc', type=Path, help='Use a local binary; the pinned SHA-256 is still verified')
    parser.add_argument('--no-desktop', action='store_true')
    startup = parser.add_mutually_exclusive_group()
    startup.add_argument('--autostart', dest='autostart', action='store_true', default=None, help='Start services at graphical login; bookmarks then work')
    startup.add_argument('--no-autostart', dest='autostart', action='store_false', help='Disable start at graphical login')
    parser.add_argument('--terminal-setup', action='store_true', help='Configure the first camera in the terminal instead of the browser')
    args = parser.parse_args()
    os.umask(0o077)
    if args.config:
        config = read(args.config)
    elif (args.install_dir/'settings.json').exists():
        config = read(args.install_dir/'settings.json')
        print('Mantendo a configuração privada existente.')
    elif not args.terminal_setup:
        config = empty()
        print('Cadastre suas câmeras pelo painel após abrir o atalho.')
    else:
        config = dict(DEFAULTS)
        config['host'] = input('IP local da câmera: ').strip()
        config['username'] = input('Usuário RTSP [admin]: ').strip() or 'admin'
        config['password'] = getpass.getpass('Senha RTSP/NVR (não será exibida): ')
        config['ptz_enabled'] = input('Habilitar o perfil de movimento Yoosee? [s/N]: ').strip().lower() == 's'
        config = {**empty(), 'cameras': normalize(config)['cameras']}
    destination = install(config, args.install_dir, args.go2rtc, not args.no_desktop, args.autostart)
    print(f'Instalado em {destination}\nAbra “Câmera local” no menu de aplicativos ou execute:\n{destination / "abrir-camera"}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError, EOFError) as exc:
        raise SystemExit(str(exc)) from None
