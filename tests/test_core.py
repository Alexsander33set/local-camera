import hashlib
import http.client
import importlib
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/'camera_local'))
import install
from settings import validate, write, read


def config():
    return validate({'host':'192.168.50.20','username':'admin','password':'test#:@"\\password','ptz_enabled':True})


class SettingsTests(unittest.TestCase):
    def test_rejects_external_hosts_and_bad_ports(self):
        for host in ['8.8.8.8','127.0.0.1','example.com','0.0.0.0','::1']:
            with self.subTest(host=host), self.assertRaises(ValueError):validate({**config(),'host':host})
        with self.assertRaises(ValueError):validate({**config(),'step_seconds':2})
        with self.assertRaises(ValueError):validate({**config(),'panel_port':1984})

    def test_private_roundtrip_and_url_encoding(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'settings.json';write(path,config())
            self.assertEqual(read(path),config());self.assertEqual(path.stat().st_mode&0o777,0o600)
            yaml=install.build_go2rtc(config(),Path(tmp))
            line=next(x for x in yaml.splitlines() if x.startswith('  camera:'))
            from urllib.parse import urlsplit,unquote
            url=json.loads(line.split(': ',1)[1]);parsed=urlsplit(url)
            self.assertEqual(unquote(parsed.password),config()['password'])
            self.assertEqual(parsed.path,'/onvif1');self.assertEqual(parsed.fragment,'')
            self.assertIn('listen: ""',yaml);self.assertNotIn('0.0.0.0',yaml)

    def test_install_keeps_secrets_outside_static_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);binary=root/'binary';binary.write_bytes(b'fixture')
            digest=hashlib.sha256(b'fixture').hexdigest()
            with patch.dict(install.ASSETS,{'test-cpu':('fixture',digest)}),patch('platform.machine',return_value='test-cpu'):
                target=install.install(config(),root/'runtime',binary,desktop=False)
            self.assertEqual((target/'settings.json').stat().st_mode&0o777,0o600)
            self.assertEqual(target.stat().st_mode&0o777,0o700)
            self.assertIn('http://127.0.0.1:1984',(target/'app.js').read_text())
            self.assertNotIn('__ASSET_VERSION__',(target/'web/player.html').read_text())
            self.assertNotIn('__ASSET_VERSION__',(target/'web/player.js').read_text())
            for f in (target/'web').rglob('*'):
                if f.is_file():self.assertNotIn(config()['password'],f.read_text())
            self.assertFalse((target/'web/settings.json').exists())

    def test_bad_binary_aborts_before_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);binary=root/'bad';binary.write_bytes(b'not official')
            with self.assertRaises(ValueError):install.install(config(),root/'runtime',binary,desktop=False)
            self.assertFalse((root/'runtime').exists())


class ControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();path=Path(cls.tmp.name)/'settings.json';write(path,config())
        with patch.dict(os.environ,{'CAMERA_LOCAL_CONFIG':str(path)}):cls.module=importlib.import_module('control_server')

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def test_stop_even_after_timeout_and_no_queue(self):
        c=self.module.MANAGER.controllers['camera'];calls=[]
        def soap(op,inner,after_send=None):
            calls.append(op)
            if after_send:after_send()
            if op=='ContinuousMove':raise TimeoutError()
            return {'acknowledged':False}
        with patch.object(c,'soap',soap),patch.dict(c.config,{'step_seconds':.1}):
            with self.assertRaises(TimeoutError):c.move('left')
        self.assertEqual(calls,['ContinuousMove','Stop','Stop']);self.assertFalse(c.lock.locked())
        c.lock.acquire()
        try:
            with patch.object(c,'soap') as send:
                with self.assertRaises(BlockingIOError):c.move('right')
                send.assert_not_called()
        finally:c.lock.release()

    def test_http_controls_require_token_and_same_origin(self):
        c=self.module
        server=c.ThreadingHTTPServer(('127.0.0.1',0),c.Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        port=server.server_address[1]
        try:
            with patch.object(c,'PORT',port),patch.object(c.MANAGER.controllers['camera'],'move') as move:
                def request(headers,body=b'{"direction":"left"}'):
                    client=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
                    client.request('POST','/api/move',body=body,headers={'Content-Type':'application/json',**headers})
                    response=client.getresponse();response.read();status=response.status;client.close();return status
                self.assertEqual(request({}),403)
                self.assertEqual(request({'X-Camera-Token':c.TOKEN,'Origin':'https://example.com'}),403)
                self.assertEqual(request({'X-Camera-Token':c.TOKEN},b'[]'),400)
                move.assert_not_called()
        finally:server.shutdown();server.server_close();thread.join()


if __name__=='__main__':unittest.main()
