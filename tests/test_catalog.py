import copy
import json
from pathlib import Path
import tempfile
import time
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

    def test_first_install_waits_for_a_camera_and_remembers_the_selected_network(self):
        write(self.path, empty())
        self.manager = Manager(self.path, apply=lambda: None)
        networks = [{'name':'eth0','network':'192.168.50.0/24'}, {'name':'test0','network':'192.168.51.0/24'}]
        with patch('discovery.interfaces', return_value=networks), patch('discovery.discover') as discover:
            view = self.manager.view()
            self.assertTrue(view['auto_discovery'] and view['auto_rebind'])
            self.assertEqual(view['discovery_interface'], '')
            self.manager.automatic_scan()
            discover.assert_not_called()
            discover.return_value = [dict(host='192.168.51.20',identity='',yoosee_id='123',rtsp_port=554)]
            with patch('discovery.reachable_macs', return_value={'192.168.51.20':'02:01:02:03:04:05'}):
                found = self.manager.scan('test0')['discovered'][0]
            self.change('save', camera={'name':'Front','username':'admin','password':'fixture'},
                        discovery_id=found['discovery_id'], confirm_credentials=True)
            stored = read(self.path)
            self.assertEqual(stored['discovery_interface'], 'test0')
            self.assertEqual(stored['cameras'][0]['mac'], '02:01:02:03:04:05')

    def test_automatic_network_selection_requires_a_unique_matching_subnet(self):
        self.manager.config.update(auto_discovery=True, auto_rebind=True)
        networks = [{'name':'eth0','network':'192.168.50.0/24'}, {'name':'vpn','network':'10.0.0.0/24'}]
        self.assertEqual(self.manager.discovery_interface(networks), 'eth0')
        networks.append({'name':'wifi','network':'192.168.50.0/24'})
        self.assertEqual(self.manager.discovery_interface(networks), '')
        with patch('discovery.interfaces', return_value=networks), patch.object(self.manager,'scan') as scan:
            self.manager.automatic_scan()
            scan.assert_not_called()

    def test_multiple_cameras_have_separate_sources_and_credentials(self):
        second = {k: v for k, v in self.manager.config['cameras'][0].items() if k not in ('id', 'identity', 'yoosee_id')}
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

    def automatic(self, results, macs, interface='test0', automatic=True):
        self.manager.scan_time = 0
        with patch('discovery.discover', return_value=results), patch('discovery.reachable_macs', return_value=macs):
            return self.manager.scan(interface, automatic=automatic)

    def test_learn_mac_only_at_known_address_then_follow_id_and_mac_after_restart(self):
        self.manager.config.update(auto_discovery=True, auto_rebind=True, discovery_interface='test0')
        original = self.manager.config['cameras'][0]
        original.update(yoosee_id='123', identity=EPR)
        old, new, mac = original['host'], '192.168.50.99', '02:01:02:03:04:05'
        found = dict(host=new, identity='', yoosee_id='123', rtsp_port=554)
        self.automatic([found], {new:mac})
        self.assertNotIn('mac', original)
        view = self.automatic([{**found, 'host':old}], {old:mac})
        self.assertNotIn(mac, json.dumps(view))
        self.assertEqual(read(self.path)['cameras'][0]['mac'], mac)
        self.manager = Manager(self.path, apply=lambda: None)
        view = self.automatic([found], {new:mac})
        self.assertEqual(view['updated_addresses'], {'camera':new})
        self.assertEqual(read(self.path)['cameras'][0], {**original, 'mac':mac, 'host':new})
        self.assertIn(new, (self.path.parent/'go2rtc.yaml').read_text())

    def test_automatic_address_requires_unique_consistent_evidence_and_permission(self):
        self.manager.config.update(auto_discovery=True, auto_rebind=True, discovery_interface='test0')
        old, new, other, mac = config()['host'], '192.168.50.99', '192.168.50.98', '02:01:02:03:04:05'
        self.manager.config['cameras'][0].update(yoosee_id='123', identity=EPR, mac=mac)
        found = dict(host=new, identity='', yoosee_id='123', rtsp_port=554)
        for results, macs, options in [
            ([found], {}, {}), ([found], {new:'02:01:02:03:04:06'}, {}),
            ([found], {new:mac, other:mac}, {}), ([found, {**found,'host':other}], {new:mac}, {}),
            ([{**found,'yoosee_id':'456'}], {new:mac}, {}), ([{**found,'identity':'different'}], {new:mac}, {}),
            ([{**found,'rtsp_port':8554}], {new:mac}, {}), ([found], {new:mac}, {'interface':'test1'}),
            ([found], {new:mac}, {'automatic':False})]:
            with self.subTest(results=results, macs=macs, options=options):
                self.automatic(results, macs, **options)
                self.assertEqual(self.manager.camera('camera')['host'], old)
        self.manager.config['auto_rebind'] = False
        self.automatic([found], {new:mac})
        self.assertEqual(self.manager.revision, 0)

    def test_recover_second_custom_rtsp_port(self):
        self.manager.config.update(auto_discovery=True, auto_rebind=True, discovery_interface='test0')
        first = self.manager.config['cameras'][0]
        first.update(yoosee_id='123', rtsp_port=8554)
        second = dict(first, id='back', host='192.168.50.21', yoosee_id='456', rtsp_port=9554, mac='02:01:02:03:04:05')
        self.manager.config['cameras'].append(second)
        network = dict(name='test0', address='192.168.50.10', network='192.168.50.0/24')
        new = '192.168.50.99'
        found = dict(host=new, identity='', yoosee_id='456', source='yoosee')
        with patch('discovery.interfaces', return_value=[network]), patch('discovery._discover_onvif', return_value=[]), \
                patch('yoosee_discovery.discover', return_value=[found]), \
                patch('discovery.reachable_macs', return_value={new:second['mac']}), \
                patch('discovery.discover_rtsp', return_value=[]) as sweep, \
                patch('discovery.probe_rtsp', return_value={'rtsp_port':9554}) as probe:
            self.manager.scan('test0', automatic=True)
            self.assertEqual(self.manager.camera('back')['host'], new)
            self.assertEqual(self.manager.camera('camera')['host'], first['host'])
            sweep.assert_called_once_with(network, (554,8554))
            probe.assert_called_once()
            self.assertEqual(probe.call_args.args[:3], (new, network['address'], (9554,)))

            # An unrelated service on 554 cannot substitute for the configured port.
            found['host'] = '192.168.50.98'
            sweep.return_value = [dict(host=found['host'], identity='', source='rtsp', rtsp_port=554)]
            probe.return_value = None
            self.manager.scan_time = 0
            with patch('discovery.reachable_macs', return_value={found['host']:second['mac']}):
                self.manager.scan('test0', automatic=True)
            self.assertEqual(probe.call_count, 2)
            self.assertEqual(self.manager.camera('back')['host'], new)

    def test_two_cameras_can_swap_ips_only_when_both_are_identified(self):
        self.manager.config.update(auto_discovery=True, auto_rebind=True, discovery_interface='test0')
        first = self.manager.config['cameras'][0]
        first.update(yoosee_id='123', mac='02:01:02:03:04:05')
        second = dict(first, id='back', host='192.168.50.21', yoosee_id='456', mac='02:01:02:03:04:06', password='other')
        self.manager.config['cameras'].append(second)
        hosts = [second['host'], first['host']]
        results = [dict(host=host, yoosee_id=c['yoosee_id'], identity='', rtsp_port=554) for c,host in zip([first,second],hosts)]
        macs = {hosts[0]:first['mac'], hosts[1]:second['mac']}
        self.automatic(results[:1], macs)
        self.assertEqual(self.manager.revision, 0)
        self.automatic(results, macs)
        self.assertEqual(self.manager.revision, 1)
        self.assertEqual(read(self.path)['cameras'], [{**first,'host':hosts[0]}, {**second,'host':hosts[1]}])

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
        self.assertEqual(self.manager.view()['discovered'], [])

    def test_failed_scan_invalidates_old_results(self):
        self.scan([{'host':'192.168.50.99','onvif_port':5000,'identity':EPR}])
        self.manager.scan_time -= 11
        with patch('discovery.discover', side_effect=OSError):
            with self.assertRaises(OSError): self.manager.scan('test0')
        self.assertEqual(self.manager.results, {})

    def test_automatic_refresh_preserves_unchanged_results_and_pending_selection(self):
        found = {'host':'192.168.50.99','rtsp_port':554,'identity':'','source':'rtsp'}
        original = self.scan([found])['discovered'][0]
        self.manager.scan_time -= 11
        def scanning(interface, **kwargs):
            # A poll or a confirmation during the scan still sees the recent result.
            self.assertEqual(self.manager.view()['discovered'][0]['discovery_id'],original['discovery_id'])
            self.assertEqual(self.manager.result(original['discovery_id'])['host'],found['host'])
            return [found]
        with patch('discovery.discover',side_effect=scanning):
            refreshed = self.manager.scan('test0')['discovered'][0]
        self.assertEqual(refreshed['discovery_id'],original['discovery_id'])
        self.manager.scan_time -= 11
        with patch('discovery.discover',return_value=[{**found,'host':'192.168.50.98'}]):
            moved = self.manager.scan('test0')['discovered'][0]
        self.assertNotEqual(moved['discovery_id'],original['discovery_id'])
        with self.assertRaises(ValueError): self.manager.result(original['discovery_id'])

    def test_automatic_discovery_does_not_probe_a_healthy_stream_and_is_rate_limited(self):
        self.manager.config.update(auto_discovery=True,discovery_interface='test0')
        with patch('manager.time.monotonic',return_value=1000):
            self.manager.note_playback('camera',{'ready':4,'paused':False,'time':1,'decoded':1})
            self.manager.note_playback('camera',{'ready':4,'paused':False,'time':2,'decoded':2})
            with patch.object(self.manager,'scan') as scan:
                self.manager.automatic_scan();scan.assert_not_called()
        with patch('manager.time.monotonic',return_value=1100),patch.object(self.manager,'scan') as scan:
            self.manager.automatic_scan();scan.assert_called_once_with('test0', automatic=True)
            self.manager.automatic_scan();scan.assert_called_once()

    def test_stale_revision_and_unknown_identity_rejected(self):
        with self.assertRaises(BlockingIOError): self.manager.change('remove', {'revision':99,'id':'camera'})
        self.manager.config['cameras'][0]['identity'] = EPR
        result = self.scan([{'host':'192.168.50.99','onvif_port':5000,'identity':EPR.replace('12345678','22345678')}])
        with self.assertRaises(ValueError):
            self.change('rebind', id='camera', discovery_id=result['discovered'][0]['discovery_id'], confirm_credentials=True)

    def test_rtsp_fallback_rebind_requires_consent_and_clears_unobserved_identity(self):
        self.manager.config['cameras'][0]['identity'] = EPR
        current = copy.deepcopy(self.manager.config['cameras'][0])
        result = self.scan([{'host':'192.168.50.99','rtsp_port':8554,'identity':'','source':'rtsp'}])['discovered'][0]
        with self.assertRaises(ValueError):
            self.change('rebind', id='camera', discovery_id=result['discovery_id'])
        self.change('rebind', id='camera', discovery_id=result['discovery_id'], confirm_credentials=True)
        saved = read(self.path)['cameras'][0]
        expected = {**current, 'host':'192.168.50.99', 'rtsp_port':8554, 'identity':''}
        self.assertEqual(saved, expected)

    def test_rtsp_fallback_can_add_camera_without_an_advertised_onvif_port(self):
        result = self.scan([{'host':'192.168.50.99','rtsp_port':8554,'identity':'','source':'rtsp'}])['discovered'][0]
        self.change('save', camera={'name':'Outra câmera','password':'fixture','username':'admin'},
                    discovery_id=result['discovery_id'], confirm_credentials=True)
        saved = read(self.path)['cameras'][1]
        self.assertEqual((saved['host'],saved['rtsp_port'],saved['identity']),('192.168.50.99',8554,''))

    def test_invalid_catalog_does_not_overwrite(self):
        original = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.change('save', camera={'host':'8.8.8.8','name':'Bad','username':'admin','password':'fake'}, confirm_credentials=True)
        self.assertEqual(self.path.read_bytes(), original)
        current = normalize(config()); other = copy.deepcopy(current['cameras'][0])
        other.update(id='camera_leve', host='192.168.50.21'); current['cameras'].append(other)
        with self.assertRaises(ValueError): normalize(current)


    def test_yoosee_id_migration_and_validation(self):
        old = normalize(config())
        old['version'] = 2
        old['cameras'][0].pop('yoosee_id')
        migrated = normalize(old)
        self.assertEqual(migrated['version'], 3)
        self.assertEqual(migrated['cameras'][0]['yoosee_id'], '')
        for invalid in (123, '0', '01', '-1', '18446744073709551616', '<script>'):
            migrated['cameras'][0]['yoosee_id'] = invalid
            with self.assertRaises(ValueError): normalize(migrated)
        migrated['cameras'][0]['yoosee_id'] = '18446744073709551615'
        self.assertEqual(normalize(migrated)['cameras'][0]['yoosee_id'], '18446744073709551615')

    def test_yoosee_bind_then_find_changed_ip_preserves_password(self):
        original = self.manager.config['cameras'][0].copy()
        found = {'host':original['host'], 'identity':'', 'yoosee_id':'4294967297', 'source':'yoosee'}
        result = self.scan([found])['discovered'][0]
        self.change('rebind', id='camera', discovery_id=result['discovery_id'], confirm_credentials=True)
        result = self.scan([{**found, 'host':'192.168.50.99'}])['discovered'][0]
        self.assertEqual(result['matches'], ['camera'])
        self.assertEqual(self.manager.config['cameras'][0]['host'], original['host'])
        with self.assertRaises(ValueError):
            self.change('rebind', id='camera', discovery_id=result['discovery_id'])
        self.change('rebind', id='camera', discovery_id=result['discovery_id'], confirm_credentials=True)
        saved = read(self.path)['cameras'][0]
        self.assertEqual(saved['password'], original['password'])
        self.assertEqual(saved['yoosee_id'], '4294967297')
        self.assertEqual(self.manager.controllers['camera'].config['host'], '192.168.50.99')
        self.assertIn('192.168.50.99', (self.path.parent/'go2rtc.yaml').read_text())
        self.change('rebind', id='camera', host='192.168.50.98', confirm_credentials=True)
        self.assertEqual(read(self.path)['cameras'][0]['yoosee_id'], '')

    def test_conflicting_identity_cannot_be_overruled_by_matching_other_protocol(self):
        self.manager.config['cameras'][0].update(identity=EPR, yoosee_id='4294967297')
        for extra in ({'identity':EPR, 'yoosee_id':'4294967298'},
                      {'identity':EPR.replace('12345678','22345678'), 'yoosee_id':'4294967297'}):
            result = self.scan([{'host':'192.168.50.99', **extra}])['discovered'][0]
            self.assertEqual(result['matches'], [])
            with self.assertRaises(ValueError):
                self.change('rebind', id='camera', discovery_id=result['discovery_id'], confirm_credentials=True)

    def test_duplicate_yoosee_ids_and_same_host_conflicts_are_blocked(self):
        self.manager.config['cameras'][0]['yoosee_id'] = '4294967297'
        results = self.scan([{'host':host, 'identity':'', 'yoosee_id':'4294967297'}
                             for host in ('192.168.50.98','192.168.50.99')])['discovered']
        for result in results:
            self.assertTrue(result['ambiguous'])
            self.assertEqual(result['matches'], [])
            with self.assertRaises(ValueError): self.manager.result(result['discovery_id'])
        result = self.scan([{'host':'192.168.50.99','identity':'','yoosee_id':'4294967297','identity_conflict':True}])['discovered'][0]
        with self.assertRaises(ValueError): self.manager.result(result['discovery_id'])

    def test_add_from_yoosee_and_expiration(self):
        found = {'host':'192.168.50.99','identity':'','yoosee_id':'4294967297','source':'yoosee'}
        result = self.scan([found])['discovered'][0]
        added = self.change('save', camera={'name':'Fundos','host':found['host'],'password':'fixture-new'},
                            discovery_id=result['discovery_id'], confirm_credentials=True)
        self.assertEqual(read(self.path)['cameras'][1]['yoosee_id'], found['yoosee_id'])
        self.assertNotIn('fixture-new', json.dumps(added))
        self.manager.scan_time -= 121
        with self.assertRaises(ValueError): self.manager.result(result['discovery_id'])


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        # Unit tests never send real broadcast packets.
        patcher = patch('discovery.yoosee_discovery.discover', return_value=[])
        self.yoosee_discover = patcher.start()
        self.addCleanup(patcher.stop)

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

    def test_rtsp_probe_recognizes_protocol_without_sending_credentials(self):
        with patch('socket.create_connection') as connect:
            sock = connect.return_value.__enter__.return_value
            sock.recv.side_effect = [b'RTSP/1.0 401 Unauthorized\r\n', b'CSeq: 1\r\n\r\n']
            result = discovery.probe_rtsp('192.168.50.99','192.168.50.10',(554,),time.monotonic()+3)
            self.assertEqual(result, {'host':'192.168.50.99','rtsp_port':554,'identity':'','source':'rtsp'})
            connect.assert_called_once_with(('192.168.50.99',554),timeout=.4,source_address=('192.168.50.10',0))
            payload = sock.sendall.call_args.args[0]
            self.assertTrue(payload.startswith(b'OPTIONS * RTSP/1.0\r\n'))
            self.assertNotIn(b'Authorization',payload)

    def test_open_port_and_http_response_are_not_camera_results(self):
        for response in (b'',b'HTTP/1.1 200 OK\r\n\r\n',b'garbage\r\n\r\n'):
            with patch('socket.create_connection') as connect:
                connect.return_value.__enter__.return_value.recv.return_value = response
                self.assertIsNone(discovery.probe_rtsp('192.168.50.99','192.168.50.10',(554,),time.monotonic()+1))
        with patch('socket.create_connection') as connect:
            self.assertIsNone(discovery.probe_rtsp('192.168.50.99','192.168.50.10',(554,),time.monotonic()-1))
            connect.assert_not_called()

    def test_rtsp_scan_bounds_large_network_to_local_block_and_excludes_own_address(self):
        selected = {'network':'192.168.0.0/16','address':'192.168.50.10'}
        with patch('discovery.probe_rtsp', return_value=None) as probe:
            self.assertEqual(discovery.discover_rtsp(selected),[])
            hosts = [call.args[0] for call in probe.call_args_list]
            self.assertEqual(len(hosts),253)
            self.assertTrue(all(h.startswith('192.168.50.') for h in hosts))
            self.assertNotIn('192.168.50.10',hosts)

    def test_rtsp_discovery_merges_with_onvif_and_does_not_replace_identity(self):
        selected = {'name':'eth0','network':'192.168.50.0/24','address':'192.168.50.10'}
        onvif = {'host':'192.168.50.20','identity':EPR,'onvif_port':5000,'source':'onvif'}
        rtsp = [{'host':host,'rtsp_port':554,'identity':'','source':'rtsp'} for host in ('192.168.50.20','192.168.50.99')]
        with patch('discovery.interfaces',return_value=[selected]), patch('discovery._discover_onvif',return_value=[onvif]), patch('discovery.discover_rtsp',return_value=rtsp):
            results = discovery.discover('eth0')
        self.assertEqual(len(results),2)
        self.assertEqual(results[0]['identity'],EPR)
        self.assertEqual(results[0]['rtsp_port'],554)
        self.assertEqual(results[1]['source'],'rtsp')

    def test_multicast_socket_failure_does_not_prevent_rtsp_discovery(self):
        selected = {'name':'eth0','network':'192.168.50.0/24','address':'192.168.50.10'}
        rtsp = [{'host':'192.168.50.99','rtsp_port':554,'identity':'','source':'rtsp'}]
        with patch('discovery.interfaces',return_value=[selected]), patch('discovery._discover_onvif',side_effect=OSError), patch('discovery.discover_rtsp',return_value=rtsp):
            self.assertEqual(discovery.discover('eth0'),rtsp)

    def test_yoosee_rtsp_onvif_merge_and_partial_protocol_failure(self):
        selected = {'name':'eth0','network':'192.168.50.0/24','address':'192.168.50.10'}
        yoosee = {'host':'192.168.50.99','identity':'','yoosee_id':'4294967297','source':'yoosee'}
        rtsp = {'host':yoosee['host'],'rtsp_port':554,'identity':'','source':'rtsp'}
        self.yoosee_discover.return_value = [yoosee]
        with patch('discovery.interfaces',return_value=[selected]), patch('discovery._discover_onvif',side_effect=OSError), patch('discovery.discover_rtsp',return_value=[rtsp]):
            results = discovery.discover('eth0')
        self.assertEqual(len(results),1)
        self.assertEqual(results[0]['yoosee_id'],yoosee['yoosee_id'])
        self.assertEqual(results[0]['rtsp_port'],554)
        self.assertEqual(results[0]['source'],'yoosee')
        merged = discovery.merge_results([{'host':yoosee['host'],'identity':EPR,'onvif_port':5000,'source':'onvif'}, yoosee, rtsp])
        self.assertEqual(merged[0]['identity'],EPR)
        self.assertEqual(merged[0]['yoosee_id'],yoosee['yoosee_id'])
        conflicts = discovery.merge_results([yoosee,{**yoosee,'yoosee_id':'4294967298'},rtsp])
        self.assertTrue(conflicts[0]['identity_conflict'])


class WindowsDiscoveryTests(unittest.TestCase):
    def test_native_windows_table_excludes_inactive_addresses(self):
        import struct
        import socket
        data = struct.pack('<I', 4) + b''.join(
            struct.pack('<4sI4sIIHH', socket.inet_aton('192.168.50.2'), 7,
                        socket.inet_aton('255.255.255.0'), 1, 65535, 0, flags)
            for flags in (5, 8, 64, 128))
        self.assertEqual(discovery.parse_windows_addresses(data), [(7, '192.168.50.2', '255.255.255.0')])
        with self.assertRaises(ValueError):
            discovery.parse_windows_addresses(data[:-1])

    @patch('discovery.os.name', 'nt')
    @patch('discovery.windows_addresses')
    @patch('discovery.windows_rows')
    def test_only_private_ipv4_and_valid_neighbors(self, query, addresses):
        addresses.return_value = [(7, address, '255.255.255.0')
                              for address in ['192.168.50.2', '127.0.0.1', '169.254.1.1', '8.8.8.8']]
        self.assertEqual(discovery.interfaces(), [
            {'name':'if7', 'address':'192.168.50.2', 'network':'192.168.50.0/24'}])
        query.return_value = [{'IPAddress':'192.168.50.3', 'LinkLayerAddress':'02-00-00-AA-BB-CC'},
                              {'IPAddress':'192.168.50.4', 'LinkLayerAddress':'00-00-00-00-00-00'}]
        self.assertEqual(discovery.reachable_macs('if7'), {'192.168.50.3':'02:00:00:aa:bb:cc'})
        self.assertIn('-State Reachable -InterfaceIndex 7 ', query.call_args.args[0])
        query.reset_mock()
        self.assertEqual(discovery.reachable_macs('if7;'), {})
        query.assert_not_called()

    def test_windows_network_enumeration_errors_are_not_empty_success(self):
        import subprocess
        with patch.dict('os.environ', {'SystemRoot':'C:/Windows'}), patch('discovery.subprocess.check_output') as query:
            for error in (PermissionError(), subprocess.TimeoutExpired('shell', 6), b'invalid', b'[]'):
                query.side_effect = [error]
                self.assertEqual(discovery.windows_rows('query'), [] if error == b'[]' else None)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'settings.json'
            write(path, empty())
            manager = Manager(path)
            with patch('discovery.interfaces', side_effect=[ValueError('private'), []]):
                failed = manager.view()
                self.assertIn('permissões', failed['network_error'])
                self.assertNotIn('private', str(failed))
                self.assertNotIn('network_error', manager.view())
