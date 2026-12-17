"""Real binary/install lifecycle, isolated from user settings and physical cameras.
Run with Python and CA certificates, optionally against an unpacked release.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import urllib.request

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[1])
parser.add_argument('--offline', action='store_true', help='Fail if an installation tries to download a binary.')
args = parser.parse_args()
ROOT = args.source.resolve()
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with socket.socket() as panel, socket.socket() as video:
    panel.bind(('127.0.0.1', 0))
    video.bind(('127.0.0.1', 0))
    PANEL_PORT, VIDEO_PORT = panel.getsockname()[1], video.getsockname()[1]


def get(port, path):
    with HTTP.open(f'http://127.0.0.1:{port}{path}', timeout=3) as response:
        return response.read()


def environment(base):
    env = {**os.environ, 'XDG_DATA_HOME': str(base/'data'), 'XDG_CONFIG_HOME': str(base/'config')}
    env.pop('CAMERA_LOCAL_CONFIG', None)
    if args.offline:
        env.update(http_proxy='http://127.0.0.1:1', https_proxy='http://127.0.0.1:1', no_proxy='')
    return env

with tempfile.TemporaryDirectory(prefix='camera smoke ') as tmp:
    base = Path(tmp)
    env = environment(base)
    target = base/'runtime with spaces'
    config = json.loads((ROOT/'config.example.json').read_text())
    config.update(panel_port=PANEL_PORT, video_port=VIDEO_PORT, auto_discovery=False, auto_rebind=False)
    config['cameras'][0].update(host='192.168.50.20', password='fixture-only', ptz_enabled=False)
    private = base/'private.json'
    private.write_text(json.dumps(config)); private.chmod(0o600)
    command = ['sh', str(ROOT/'install.sh'), '--config', str(private), '--install-dir', str(target)]
    def run(*args):
        subprocess.run(args, env=env, check=True, timeout=90)
    run(*command, '--autostart')
    launcher = str(target/'abrir-camera')
    assert subprocess.check_output([launcher,'--version'],env=env,text=True).strip() == (
        'Câmera local ' + (ROOT/'VERSION').read_text().strip())
    try:
        # Poison proxy settings to prove localhost health checks remain local.
        env.update(http_proxy='http://127.0.0.1:1', no_proxy='')
        run(launcher, '--serve-only')
        assert json.loads(get(PANEL_PORT, '/api/status'))['service'] == 'camera-local-controls'
        assert 'camera' in json.loads(get(VIDEO_PORT, '/api/streams'))
        assert b'__VIDEO_ORIGIN__' not in get(PANEL_PORT, '/')
        assert b'class VideoRTC' in get(VIDEO_PORT, '/video-rtc-stable.js')
        pids = [(target/f'{name}.pid').read_text() for name in ('video', 'controls')]
        run(launcher, '--serve-only')
        assert pids == [(target/f'{name}.pid').read_text() for name in ('video', 'controls')]
        assert (base/'data/applications/camera-local.desktop').exists()
        startup = base/'config/autostart/camera-local.desktop'
        assert '--serve-only' in startup.read_text()
        # Exercise mutations through HTTP, with the real video server restarted.
        token = json.loads(get(PANEL_PORT, '/api/status'))['csrf']
        def post(action, body):
            request = urllib.request.Request(f'http://127.0.0.1:{PANEL_PORT}/api/{action}',
                data=json.dumps(body).encode(), headers={'Content-Type':'application/json','X-Camera-Token':token})
            with HTTP.open(request, timeout=30) as response:
                return json.load(response)
        second = post('save', {'revision':0,'confirm_credentials':True,
            'camera':{'name':'Second fixture','host':'192.168.50.21','username':'admin','password':'second-fixture'}})
        assert len(second['catalog']['cameras']) == 2
        assert 'second-fixture' not in json.dumps(second)
        second_id = second['camera_id']
        assert second_id in json.loads(get(VIDEO_PORT, '/api/streams'))
        second = post('rebind', {'id':second_id,'revision':1,'host':'192.168.50.22','confirm_credentials':True})
        assert second['catalog']['cameras'][1]['host'] == '192.168.50.22'
        post('remove', {'id':second_id,'revision':2,'confirm_remove':True})
        assert second_id not in json.loads(get(VIDEO_PORT, '/api/streams'))
        # Another installation must not silently attach to this installation's services.
        other = base/'other-runtime'
        run('sh', str(ROOT/'install.sh'), '--config', str(private), '--install-dir', str(other),
            '--go2rtc', str(target/'go2rtc'), '--no-desktop')
        conflict = subprocess.run([str(other/'abrir-camera'), '--serve-only'], env=env,
                                  capture_output=True, text=True, timeout=15)
        assert conflict.returncode != 0 and 'outro serviço' in conflict.stderr
        get(PANEL_PORT, '/api/status')
        # Reinstall while running, using the cached official binary, with no network.
        env['https_proxy'] = 'http://127.0.0.1:1'
        run(*command)
        assert startup.exists(), 'An update must preserve the autostart preference'
        assert json.loads((target/'settings.json').read_text())['cameras'][0]['password'] == 'fixture-only'
        run(launcher, '--serve-only')
        get(PANEL_PORT, '/api/status')
        run(*command, '--no-autostart')
        assert not startup.exists()
        run(launcher, '--serve-only')
        # Broken settings must not prevent shutdown.
        (target/'settings.json').write_text('invalid JSON')
    finally:
        run(launcher, '--stop')
    for port in (VIDEO_PORT, PANEL_PORT):
        try:
            get(port, '/')
        except OSError:
            pass
        else:
            raise AssertionError(f'Listener {port} remained after shutdown')
# A new installation needs no camera credentials or terminal prompts.
with tempfile.TemporaryDirectory(prefix='camera onboarding ') as tmp:
    base = Path(tmp)
    env = environment(base)
    subprocess.run(['sh', str(ROOT/'install.sh'), '--install-dir', str(base/'runtime'), '--no-desktop'],
                   env=env, stdin=subprocess.DEVNULL, check=True, timeout=90)
    launcher = str(base/'runtime/abrir-camera')
    settings = base/'runtime/settings.json'
    config = json.loads(settings.read_text())
    assert config['cameras'] == []
    config.update(panel_port=PANEL_PORT, video_port=VIDEO_PORT, auto_discovery=False, auto_rebind=False)
    settings.write_text(json.dumps(config))
    try:
        subprocess.run([launcher, '--serve-only'], env=env, check=True, timeout=20)
        assert json.loads(get(VIDEO_PORT, '/api/streams')) == {}
        assert b'camera-form' in get(PANEL_PORT, '/')
    finally:
        subprocess.run([launcher, '--stop'], env=env, check=True, timeout=20)
print('PASS: real install, private config, desktop, autostart, start twice, HTTP camera lifecycle, offline update, stop, empty onboarding')
