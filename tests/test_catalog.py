import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_core import config
from catalog import normalize, empty, public
from manager import Manager
from settings import write, read
from stream_config import build_go2rtc
import discovery

EPR = 'urn:uuid:12345678-1234-1234-1234-123456789012'


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'settings.json'; write(self.path, config())
        self.manager = Manager(self.path, apply=lambda: None)

    def change(self, action, **body):
        return self.manager.change(action, {'revision': self.manager.revision, **body})

    def test_migration_and_empty_install(self):
        migrated = normalize(config())
        self.assertEqual(migrated['cameras'][0]['password'], config()['password'])
        self.assertEqual(migrated['cameras'][0]['id'], 'camera')
        self.assertEqual(normalize(migrated), migrated)
        self.assertIn('streams: {}', build_go2rtc(empty(), self.path.parent))
        self.assertNotIn(config()['password'], json.dumps(public(migrated)))

    def test_multiple_cameras_have_separate_sources_and_credentials(self):
        second = {k: v for k, v in self.manager.config['cameras'][0].items() if k not in ('id', 'identity')}
        second.update(host='192.168.50.21', name='Fundos', password='second-only')
        result = self.change('save', camera=second, confirm_credentials=True)
        self.assertEqual(len(result['catalog']['cameras']), 2)
        self.assertNotIn('second-only', json.dumps(result))
        stored = read(self.path)
        self.assertEqual(stored['cameras'][0]['password'], config()['password'])
        self.assertEqual(stored['cameras'][1]['password'], 'second-only')
        yaml = build_go2rtc(stored, self.path.parent)
        self.assertIn(result['camera_id'] + '_leve:', yaml)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.path.parent/'go2rtc.yaml').stat().st_mode & 0o777, 0o600)
        self.change('remove', id=result['camera_id'], confirm_remove=True)
        self.assertEqual(len(read(self.path)['cameras']), 1)

    def test_edit_preserves_secret_but_cannot_change_host(self):
        self.change('save', id='camera', camera={'name':'Entrada','password':''}, confirm_credentials=True)
        self.assertEqual(read(self.path)['cameras'][0]['password'], config()['password'])
        with self.assertRaises(ValueError):
            self.change('save', id='camera', camera={'host':'192.168.50.22'}, confirm_credentials=True)
        with self.assertRaises(ValueError):
            self.change('rebind', id='camera', host='192.168.50.22')
        with self.assertRaises(ValueError):
            self.change('rebind', id='camera', host='127.0.0.1', confirm_credentials=True)
        self.assertEqual(read(self.path)['cameras'][0]['host'], config()['host'])

    def scan(self, results):
        self.manager.scan_time = 0
        with patch('discovery.discover', return_value=results): return self.manager.scan('test0')

    def test_discovery_never_moves_credentials_without_confirmation(self):
        self.manager.config['cameras'][0]['identity'] = EPR
        result = self.scan([{'host':'192.168.50.99','onvif_port':5000,'identity':EPR}])['discovered'][0]
        self.assertEqual(result['matches'], ['camera'])
        self.assertEqual(self.manager.config['cameras'][0]['host'], config()['host'])
        with self.assertRaises(ValueError):
            self.change('rebind', id='camera', discovery_id=result['discovery_id'])
        self.change('rebind', id='camera', discovery_id=result['discovery_id'], confirm_credentials=True)
        stored = read(self.path)['cameras'][0]
        self.assertEqual(stored['host'], '192.168.50.99')
        self.assertEqual(stored['password'], config()['password'])
        self.assertEqual(stored['identity'], EPR)

    def test_duplicate_or_expired_identity_cannot_rebind(self):
        results = self.scan([{'host':host,'onvif_port':5000,'identity':EPR} for host in ('192.168.50.98','192.168.50.99')])
        result_id = results['discovered'][0]['discovery_id']
        with self.assertRaises(ValueError): self.manager.result(result_id)
        results = self.scan([{'host':'192.168.50.99','onvif_port':5000,'identity':EPR}])
        self.manager.scan_time -= 121
        with self.assertRaises(ValueError): self.manager.result(results['discovered'][0]['discovery_id'])

    def test_failed_scan_invalidates_old_results(self):
        self.scan([{'host':'192.168.50.99','onvif_port':5000,'identity':EPR}])
        self.manager.scan_time -= 11
        with patch('discovery.discover', side_effect=OSError):
            with self.assertRaises(OSError): self.manager.scan('test0')
        self.assertEqual(self.manager.results, {})

    def test_stale_revision_and_unknown_identity_rejected(self):
        with self.assertRaises(BlockingIOError): self.manager.change('remove', {'revision':99,'id':'camera'})
        self.manager.config['cameras'][0]['identity'] = EPR
        result = self.scan([{'host':'192.168.50.99','onvif_port':5000,'identity':EPR.replace('12345678','22345678')}])
        with self.assertRaises(ValueError):
            self.change('rebind', id='camera', discovery_id=result['discovered'][0]['discovery_id'], confirm_credentials=True)

    def test_invalid_catalog_does_not_overwrite(self):
        original = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.change('save', camera={'host':'8.8.8.8','name':'Bad','username':'admin','password':'fake'}, confirm_credentials=True)
        self.assertEqual(self.path.read_bytes(), original)
        current = normalize(config()); other = copy.deepcopy(current['cameras'][0])
        other.update(id='camera_leve', host='192.168.50.21'); current['cameras'].append(other)
        with self.assertRaises(ValueError): normalize(current)


class DiscoveryTests(unittest.TestCase):
    def reply(self, host='192.168.50.20', relates='probe1', url=None):
        return (f'<s:Envelope xmlns:s="{discovery.S}" xmlns:a="{discovery.A}" xmlns:d="{discovery.D}">'
                f'<s:Header><a:RelatesTo>{relates}</a:RelatesTo></s:Header><s:Body><d:ProbeMatches><d:ProbeMatch>'
                f'<a:EndpointReference><a:Address>{EPR}</a:Address></a:EndpointReference>'
                f'<d:XAddrs>{url or "http://"+host+":5000/onvif/device_service"}</d:XAddrs>'
                '</d:ProbeMatch></d:ProbeMatches></s:Body></s:Envelope>').encode()

    def parse(self, data, sender='192.168.50.20'):
        return discovery.parse(data, sender, '192.168.50.0/24', 'probe1')

    def test_valid_response_and_limits(self):
        result = self.parse(self.reply())[0]
        self.assertEqual(result['identity'], EPR); self.assertEqual(result['onvif_port'],5000)
        for data in (b'bad xml', b'<!DOCTYPE evil>'+self.reply(), b'X'*32769, self.reply().decode().encode('utf-16'), self.reply(relates='unrelated')):
            self.assertEqual(self.parse(data), [])

    def test_never_follows_advertised_external_or_other_host_urls(self):
        for url in ('http://8.8.8.8/onvif/device_service', 'http://127.0.0.1/onvif/device_service',
                    'http://192.168.50.21/onvif/device_service', 'http://example.com/onvif/device_service',
                    'file:///onvif/device_service', 'http://user:pass@192.168.50.20/onvif/device_service',
                    'http://192.168.50.20:99999/onvif/device_service'):
            self.assertEqual(self.parse(self.reply(url=url)), [])
        self.assertEqual(self.parse(self.reply(host='192.168.60.20'), '192.168.60.20'), [])

    def test_unselected_network_does_not_send_probe(self):
        with patch('discovery.interfaces', return_value=[]), patch('socket.socket') as sock:
            with self.assertRaises(ValueError): discovery.discover('unknown')
            sock.assert_not_called()
