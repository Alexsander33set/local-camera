"""Run only on an isolated Windows CI worker, with a fresh user profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request

root = Path(os.environ['LOCALAPPDATA'])/'CameraLocal'
assert sys.platform == 'win32' and not root.exists()
app = root/'app'
setup = next(Path('dist').glob('*.exe')).resolve()
http = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def run(*args):
    subprocess.run(args, check=True, timeout=120)


def request(path, data=None, token='', port=1985):
    req = urllib.request.Request(f'http://127.0.0.1:{port}/{path}',
        data=json.dumps(data).encode() if data else None,
        headers={'X-Camera-Token':token, 'Content-Type':'application/json'})
    with http.open(req, timeout=35) as response:
        return response.read()


run(setup, '/S')
launcher = [app/'python.exe', app/'abrir-camera']
assert not (app/'settings.json').exists()
run(app/'python.exe', '-c', '''
from yoosee_audio import AmrEncoder
from sd_export import export_tools
from session_logs import SessionLogs
from pathlib import Path
import subprocess, tempfile
with tempfile.TemporaryDirectory() as tmp:
    assert SessionLogs(Path(tmp)).start()
encoder = AmrEncoder()
assert len(encoder.encode([0]*160)) == 32
encoder.close()
for tool in export_tools():
    subprocess.run([tool, '-version'], check=True, stdout=subprocess.DEVNULL)
''')
try:
    run(*launcher, '--serve-only')
    run(app/'pythonw.exe', app/'abrir-camera', '--serve-only')
    token = json.loads(request('api/status'))['csrf']
    assert b'__VIDEO_ORIGIN__' not in request('app.js')
    assert b'VideoRTC' in request('video-rtc-stable.js', port=1984)
    prefs = json.loads(request('api/preferences', {'revision':0,'auto_discovery':False,
        'auto_rebind':False,'interface':''}, token))
    reply = json.loads(request('api/save', {'revision':prefs['catalog']['revision'],
        'confirm_credentials':True,'camera':{'name':'Câmera teste','host':'192.168.50.20',
        'username':'admin','password':'fixture-only'}}, token))
    assert not reply['warning'] and 'fixture-only' not in str(reply)
    assert reply['camera_id'] in json.loads(request('api/streams',port=1984))
    run(setup, '/S')
    run(*launcher, '--serve-only')
    assert json.loads((app/'settings.json').read_text(encoding='utf8'))['cameras'][0]['name']=='Câmera teste'
    assert (app/'logs/services/video.jsonl').exists()
finally:
    run(*launcher, '--stop')
run(root/'Desinstalar.exe', '/S', '_?=' + str(root))
assert not (app/'python.exe').exists() and (app/'settings.json').exists()
