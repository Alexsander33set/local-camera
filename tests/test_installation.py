import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_core import config, ROOT
import install
from catalog import normalize


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.binary = self.base/'fixture'
        self.binary.write_bytes(b'fixture')
        self.target = self.base/'runtime'
        for mock in (
            patch('platform.machine', return_value='test'),
            patch.dict(install.ASSETS, {'test': ('fixture', hashlib.sha256(b'fixture').hexdigest())}),
            patch.dict(os.environ, {'XDG_DATA_HOME': str(self.base/'data'), 'XDG_CONFIG_HOME': str(self.base/'config')}),
        ):
            mock.start(); self.addCleanup(mock.stop)

    def install(self, **options):
        return install.install(config(), self.target, self.binary, **options)

    def test_new_install_enables_recovery_and_reinstall_preserves_opt_out(self):
        args = ['install.py','--install-dir',str(self.target),'--go2rtc',str(self.binary),'--no-desktop']
        with patch('sys.argv', args):
            install.main()
            path = self.target/'settings.json'
            fresh = json.loads(path.read_text())
            self.assertTrue(fresh['auto_discovery'] and fresh['auto_rebind'])
            fresh.update(auto_discovery=False, auto_rebind=False)
            path.write_text(json.dumps(fresh))
            install.main()
            self.assertEqual(json.loads(path.read_text()), fresh)

    def test_refuses_unrelated_destination_and_symlink(self):
        self.target.mkdir(); (self.target/'valuable').write_text('keep')
        with self.assertRaises(ValueError): self.install()
        self.assertEqual((self.target/'valuable').read_text(), 'keep')
        alias = self.base/'alias'; alias.symlink_to(self.target)
        with self.assertRaises(ValueError): install.install(config(), alias, self.binary)

    def test_manifest_covers_tracked_runtime_only(self):
        manifest = json.loads((ROOT/'runtime-files.json').read_text())
        self.assertIn('web/video-rtc-stable.js', manifest)
        for name in manifest:
            self.assertTrue((ROOT/'camera_local'/name).is_file())
            self.assertNotIn(Path(name).suffix, ('.json', '.yaml', '.log', '.pid'))
        self.assertNotIn('go2rtc', manifest)

    def test_update_preserves_config_and_autostart_then_disables(self):
        self.install(autostart=True)
        startup = self.base/'config/autostart/camera-local.desktop'
        self.assertIn('--serve-only', startup.read_text())
        desktop = self.base/'data/applications/camera-local.desktop'
        icon = self.target/'marca.svg'
        self.assertIn(f'Icon={icon}\n', desktop.read_text())
        self.assertEqual(icon.read_text(), (ROOT/'camera_local/marca.svg').read_text())
        self.assertEqual((self.target/'VERSION').read_text(), (ROOT/'VERSION').read_text())
        self.install()
        self.assertTrue(startup.exists())
        self.assertEqual(json.loads((self.target/'settings.json').read_text()), normalize(config()))
        self.install(autostart=False)
        self.assertFalse(startup.exists())

    def test_stop_failure_does_not_replace_payload(self):
        self.install(desktop=False)
        old = self.target/'index.html'; old.write_text('old version')
        import subprocess
        with patch('install.subprocess.run', side_effect=subprocess.TimeoutExpired('stop', 20)):
            with self.assertRaises(subprocess.TimeoutExpired): self.install(desktop=False)
        self.assertEqual(old.read_text(), 'old version')
        self.assertFalse(list(self.base.glob('.camera-local-stage-*')))

    def test_private_file_replacement_does_not_follow_symlink(self):
        victim = self.base/'valuable'; victim.write_text('keep')
        alias = self.base/'alias'; alias.symlink_to(victim)
        install.write_private(alias, 'new')
        self.assertEqual(victim.read_text(), 'keep')
        self.assertFalse(alias.is_symlink())
        self.assertEqual(alias.stat().st_mode & 0o777, 0o600)

    def test_bad_desktop_path_fails_before_install(self):
        self.target = self.base/'bad\npath'
        with self.assertRaises(ValueError): self.install()
        self.assertFalse(self.target.exists())


    def test_windows_origins_follow_current_ports_and_reset(self):
        import runpy
        install.stage_runtime(self.target, install.empty(), windows=True)
        render_windows_assets = runpy.run_path(str(self.target/'stream_config.py'))['render_windows_assets']
        self.assertFalse((self.target/'templates/stream_config.py').exists())
        for delta in (20000, 0):
            ports = dict(panel_port=1985+delta, video_port=1984+delta)
            render_windows_assets(ports, self.target)
            for path, name in [('app.js','video_port'),('web/index.html','panel_port'),('web/player.js','panel_port')]:
                self.assertIn('http://127.0.0.1:' + str(ports[name]), (self.target/path).read_text())

if __name__ == '__main__':
    unittest.main()
