import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from test_core import config
from manager import Manager
from settings import write
from session_logs import SessionLogs


class ApiTests(unittest.TestCase):
    def setUp(self):
        # Reuse the module safely, but give each test a fresh isolated catalog.
        import sys, importlib, os
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name)/'settings.json'; write(path, config())
        with patch.dict(os.environ, {'CAMERA_LOCAL_CONFIG':str(path)}):
            self.module = importlib.import_module('control_server')
        manager = Manager(path, apply=lambda:None)
        mock = patch.object(self.module, 'MANAGER', manager); mock.start(); self.addCleanup(mock.stop)
        mock = patch.object(self.module, 'LOGS', SessionLogs(Path(self.tmp.name)/'logs')); mock.start(); self.addCleanup(mock.stop)
        self.manager = manager
        self.server = self.module.ThreadingHTTPServer(('127.0.0.1',0), self.module.Handler)
        self.port = self.server.server_address[1]
        mock = patch.object(self.module, 'PORT', self.port); mock.start(); self.addCleanup(mock.stop)
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True); self.thread.start()
        self.addCleanup(self.shutdown)

    def shutdown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1',self.port,timeout=3)
        conn.request(method,path,body=json.dumps(body) if body is not None else None,headers=headers or {})
        response=conn.getresponse();data=response.read();status=response.status;conn.close()
        return status,json.loads(data)

    def test_all_mutations_reject_missing_token_cross_origin_and_cross_site(self):
        for path in ('save','remove','rebind','preferences','discover','move','stop','spotlight','sd-list','sd-media','talk','diagnose','session','events','playback'):
            for headers in ({}, {'X-Camera-Token':self.module.TOKEN,'Origin':'https://attacker.invalid'},
                            {'X-Camera-Token':self.module.TOKEN,'Sec-Fetch-Site':'cross-site'}):
                with self.subTest(path=path, headers=headers):
                    status,_=self.request('POST','/api/'+path,{},headers)
                    self.assertEqual(status,403)
        self.assertEqual(self.manager.revision,0)

    def test_catalog_requires_token_and_never_returns_password(self):
        self.assertEqual(self.request('GET','/api/catalog')[0],403)
        status,data=self.request('GET','/api/catalog',headers={'X-Camera-Token':self.module.TOKEN})
        self.assertEqual(status,200)
        self.assertNotIn(config()['password'],json.dumps(data))
        self.assertNotIn('password',data['cameras'][0])
        self.assertEqual(self.request('GET','/api/status',headers={'Host':'attacker.invalid'})[0],403)

    def test_sd_and_light_route_registered_requests_and_reject_unpaired_camera(self):
        headers={'X-Camera-Token':self.module.TOKEN,'Content-Type':'application/json'}
        with patch.object(self.manager,'sd_list',return_value={'ok':True,'entries':[]}) as listing:
            body={'id':'camera','kind':'files','start_ms':0,'end_ms':10,'page':0}
            self.assertEqual(self.request('POST','/api/sd-list',body,headers)[0],200)
            listing.assert_called_once_with(body)
        with patch.object(self.manager,'spotlight',return_value={'ok':True,'enabled':False}) as light:
            body={'id':'camera','action':'status'}
            self.assertEqual(self.request('POST','/api/spotlight',body,headers)[0],200)
            light.assert_called_once_with(body)
        self.assertEqual(self.request('POST','/api/sd-list',{'id':'camera','kind':'files'},headers)[0],400)

    def test_talk_requires_registered_pairing_and_routes_scoped_chunks(self):
        headers={'X-Camera-Token':self.module.TOKEN,'Content-Type':'application/json'}
        self.assertEqual(self.request('POST','/api/talk',{'id':'camera','action':'start'},headers)[0],400)
        body={'id':'camera','action':'chunk','session':'synthetic','sequence':0,'pcm':'AAAA'}
        with patch.object(self.manager,'talk',return_value={'ok':True}) as handle:
            self.assertEqual(self.request('POST','/api/talk',body,headers)[0],200)
            handle.assert_called_once_with(body)
        self.assertEqual(self.request('POST','/api/talk',{'id':'camera','action':'stop','session':'wrong'},headers)[0],400)

    def test_http_mutation_and_revision_conflict(self):
        headers={'X-Camera-Token':self.module.TOKEN,'Content-Type':'application/json'}
        status,data=self.request('POST','/api/save',{'id':'camera','revision':0,'camera':{'name':'Entrada'},'confirm_credentials':True},headers)
        self.assertEqual(status,200);self.assertEqual(data['catalog']['cameras'][0]['name'],'Entrada')
        self.assertEqual(self.request('POST','/api/remove',{'id':'camera','revision':0,'confirm_remove':True},headers)[0],409)
        self.assertEqual(self.request('POST','/api/save',{'revision':1,'camera':{'password':'X'*9000}},headers)[0],400)

    def test_stop_is_available_while_catalog_is_locked(self):
        controller=self.manager.controllers['camera']
        with patch.object(controller,'stop',return_value={'acknowledged':False}) as stop:
            self.manager.lock.acquire()
            try:
                headers={'X-Camera-Token':self.module.TOKEN,'Content-Type':'application/json'}
                self.assertEqual(self.request('POST','/api/move',{'id':'camera','direction':'left'},headers)[0],409)
                self.assertEqual(self.request('POST','/api/stop',{'id':'camera'},headers)[0],200)
                stop.assert_called_once()
            finally:self.manager.lock.release()

    def test_diagnostics_only_accept_registered_camera_ids(self):
        headers={'X-Camera-Token':self.module.TOKEN,'Content-Type':'application/json'}
        with patch.object(self.module,'diagnose',return_value={'code':'port_open','message':'fixture'}) as check:
            self.assertEqual(self.request('POST','/api/diagnose',{'id':'missing','host':'8.8.8.8'},headers)[0],400)
            check.assert_not_called()
            status,_=self.request('POST','/api/diagnose',{'id':'camera'},headers)
            self.assertEqual(status,200)
            self.assertEqual(check.call_args.args[0]['host'],config()['host'])

    def test_persistent_sessions_and_failure_connectivity_evidence(self):
        headers={'X-Camera-Token':self.module.TOKEN,'Content-Type':'application/json'}
        status,result=self.request('POST','/api/session',{},headers)
        self.assertEqual(status,200)
        sid=result['session_id']
        with patch.object(self.module,'diagnose',return_value={'code':'port_open','message':'fixture'}):
            self.assertEqual(self.request('POST','/api/events',{'session_id':sid,'event':'upstream_failure','camera_id':'camera',
                'data':{'code':'timeout','password':'fixture-secret'}},headers)[0],200)
        self.request('POST','/api/playback',{'session_id':sid,'camera_id':'camera','ready':4,'paused':False,'decoded':50,'time':5},headers)
        path=Path(self.tmp.name)/'logs/sessions'/f'{sid}.jsonl'
        text=path.read_text()
        self.assertIn('port_open',text)
        self.assertIn('timeout',text)
        self.assertNotIn('fixture-secret',text)
        self.assertEqual(self.request('GET','/api/logs/export')[0],403)

    def test_sd_media_auth_routing_and_private_binary_response(self):
        import io
        headers = {'X-Camera-Token':self.module.TOKEN, 'Content-Type':'application/json'}
        body = {'id':'camera', 'action':'start', 'recording_id':'a'*32}
        with patch.object(self.manager, 'sd_media', return_value={'ok':True}) as handle:
            self.assertEqual(self.request('POST', '/api/sd-media', body, headers)[0], 200)
            handle.assert_called_once_with(body)
        url = '/api/sd-file/' + 'b'*32
        with patch.object(self.manager.recordings, 'open_file') as open_file:
            self.assertEqual(self.request('GET', url)[0], 403)
            self.assertEqual(self.request('GET', url, headers={**headers,'Host':'other.invalid'})[0], 403)
            open_file.assert_not_called()
        with patch.object(self.manager.recordings, 'open_file', return_value=(io.BytesIO(b'private'), 7, 'gravacao-fixture.mp4')):
            conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
            conn.request('GET', url, headers=headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), b'private')
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            self.assertEqual(response.getheader('Content-Type'), 'video/mp4')
            self.assertIn('attachment;', response.getheader('Content-Disposition'))
            conn.close()
        self.assertEqual(self.request('GET', '/api/sd-file/../settings.json', headers=headers)[0], 404)
        self.assertEqual(self.request('POST', '/api/sd-media', body, headers)[0], 400)
