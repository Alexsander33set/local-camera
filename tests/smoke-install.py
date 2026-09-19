"""Real binary/install lifecycle, isolated from user settings and physical cameras.
Run in a clean Linux container after installing python3 + ca-certificates.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))

with tempfile.TemporaryDirectory(prefix='camera smoke ') as tmp:
    base = Path(tmp)
    env = {**os.environ, 'XDG_DATA_HOME': str(base/'data'), 'XDG_CONFIG_HOME': str(base/'config')}
    env.pop('CAMERA_LOCAL_CONFIG', None)
    target = base/'runtime with spaces'
    config = json.loads((ROOT/'config.example.json').read_text())
    config.update(host='192.168.50.20', password='fixture-only', ptz_enabled=False)
    private = base/'private.json'
    private.write_text(json.dumps(config)); private.chmod(0o600)
    command = ['sh', str(ROOT/'install.sh'), '--config', str(private), '--install-dir', str(target)]
    def run(*args):
        subprocess.run(args, env=env, check=True, timeout=90)
    def get(port, path):
        with HTTP.open(f'http://127.0.0.1:{port}{path}', timeout=3) as response:
            return response.read()
    run(*command, '--autostart')
    launcher = str(target/'abrir-camera')
    try:
        # Poison proxy settings to prove localhost health checks remain local.
        env.update(http_proxy='http://127.0.0.1:1', no_proxy='')
        run(launcher, '--serve-only')
        assert json.loads(get(1985, '/api/status'))['service'] == 'camera-local-controls'
        assert 'camera' in json.loads(get(1984, '/api/streams'))
        assert b'__VIDEO_ORIGIN__' not in get(1985, '/')
        assert b'class VideoRTC' in get(1984, '/video-rtc-stable.js')
        pids = [(target/f'{name}.pid').read_text() for name in ('video', 'controls')]
        run(launcher, '--serve-only')
        assert pids == [(target/f'{name}.pid').read_text() for name in ('video', 'controls')]
        assert (base/'data/applications/camera-local.desktop').exists()
        startup = base/'config/autostart/camera-local.desktop'
        assert '--serve-only' in startup.read_text()
        # Another installation must not silently attach to this installation's services.
        other = base/'other-runtime'
        run('sh', str(ROOT/'install.sh'), '--config', str(private), '--install-dir', str(other),
            '--go2rtc', str(target/'go2rtc'), '--no-desktop')
        conflict = subprocess.run([str(other/'abrir-camera'), '--serve-only'], env=env,
                                  capture_output=True, text=True, timeout=15)
        assert conflict.returncode != 0 and 'outro serviço' in conflict.stderr
        get(1985, '/api/status')
        # Reinstall while running, using the cached official binary, with no network.
        env['https_proxy'] = 'http://127.0.0.1:1'
        run(*command)
        assert startup.exists(), 'An update must preserve the autostart preference'
        assert json.loads((target/'settings.json').read_text())['password'] == 'fixture-only'
        run(launcher, '--serve-only')
        get(1985, '/api/status')
        run(*command, '--no-autostart')
        assert not startup.exists()
        run(launcher, '--serve-only')
        # Broken settings must not prevent shutdown.
        (target/'settings.json').write_text('invalid JSON')
    finally:
        run(launcher, '--stop')
    for port in (1984, 1985):
        try:
            get(port, '/')
        except OSError:
            pass
        else:
            raise AssertionError(f'Listener {port} remained after shutdown')
print('PASS: real install, private config, desktop, autostart, start twice, offline update while running, disable autostart, stop')
