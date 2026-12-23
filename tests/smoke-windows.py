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
programs = Path(os.environ['APPDATA'])/'Microsoft/Windows/Start Menu/Programs'
startup = programs/'Startup/Câmera local.lnk'
for name in ('Câmera local', 'Encerrar Câmera local'):
    assert (programs/'Câmera local'/(name+'.lnk')).is_file()
assert not startup.exists()
run(setup, '/S', '/AUTOSTART=1')
assert startup.is_file()
launcher = [app/'python.exe', app/'abrir-camera']
assert not (app/'settings.json').exists()
run(app/'python.exe', '-c', '''
from yoosee_audio import AmrEncoder
from sd_export import export_tools, encode_range, probe
from platform_io import open_private
from discovery import WINDOWS_ADDRESSES, interfaces, windows_rows
import os
from session_logs import SessionLogs
from pathlib import Path
import subprocess, tempfile
with tempfile.TemporaryDirectory() as tmp:
    assert SessionLogs(Path(tmp)).start()
    tools = export_tools()
    clip = Path(tmp)/'fonte.mp4'
    output = Path(tmp)/'saida.mp4'
    subprocess.run([tools[0], '-v','error','-f','lavfi','-i','color=red:s=64x48:r=10',
                    '-t','2','-c:v','libx264',str(clip)], check=True)
    encode_range(tools, [(clip,0,1000,0)],output,1000,1000000,lambda:False)
    assert probe(tools[1],output,lambda:False)[3] == 1
    with os.fdopen(open_private(output, os.O_RDONLY),'rb') as stream:
        output.unlink()
        assert stream.read(8)[4:8] == b'ftyp'
assert windows_rows(WINDOWS_ADDRESSES), 'Windows did not return any active IPv4 addresses'
interfaces()
encoder = AmrEncoder()
assert len(encoder.encode([0]*160)) == 32
encoder.close()
for tool in export_tools():
    subprocess.run([tool, '-version'], check=True, stdout=subprocess.DEVNULL)
''')
try:
    run(app/'pythonw.exe', app/'abrir-camera', '--serve-only')
    run(*launcher, '--serve-only')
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
    assert startup.is_file()
    run(setup, '/S', '/AUTOSTART=0')
    assert not startup.exists()
    config = json.loads((app/'settings.json').read_text(encoding='utf8'))
    config.update(panel_port=21985, video_port=21984, webrtc_port=28555)
    (app/'settings.json').write_text(json.dumps(config))
    run(*launcher, '--serve-only')
    assert json.loads((app/'settings.json').read_text(encoding='utf8'))['cameras'][0]['name']=='Câmera teste'
    assert (app/'logs/services/video.jsonl').exists()
    assert b'http://127.0.0.1:21984' in request('app.js', port=21985)
    assert b'http://127.0.0.1:21985' in request('player.js', port=21984)
    assert b'http://127.0.0.1:21985' in request('', port=21984)
finally:
    run(*launcher, '--stop')
run(root/'Desinstalar.exe', '/S', '_?=' + str(root))
assert not (app/'python.exe').exists() and (app/'settings.json').exists()

assert not (programs/'Câmera local').exists() and not startup.exists()
