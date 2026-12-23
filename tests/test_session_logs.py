import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from test_core import ROOT
from session_logs import SessionLogs, metrics


class SessionLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)/'logs'
        self.logs = SessionLogs(self.root, max_bytes=512, max_sessions=3)

    def test_separate_sessions_rotation_count_age_permissions_and_export(self):
        old = self.logs.start()
        for n in range(20):
            self.logs.record(old,'recovery_attempt',data={'attempt':n})
        files = list((self.root/'sessions').glob('*.jsonl'))
        self.assertEqual(len(files),2)
        self.assertTrue(all(p.stat().st_size<=512 for p in files))
        self.assertTrue(all(p.stat().st_mode & 0o777 == 0o600 for p in files))
        self.assertEqual(self.root.stat().st_mode & 0o777,0o700)
        recent = [self.logs.start() for _ in range(3)]
        self.assertFalse((self.root/'sessions'/f'{old}.jsonl').exists())
        expired = self.root/'sessions'/'20000101T000000000000Z-0000000000000000.jsonl'
        expired.write_text('{}\n')
        self.logs.prune(force=True)
        self.assertFalse(expired.exists())
        self.assertFalse(self.logs.record(old,'playing'))
        with zipfile.ZipFile(io.BytesIO(self.logs.export())) as archive:
            names = archive.namelist()
            self.assertEqual(len([n for n in names if n.endswith('.jsonl')]),3)
            self.assertNotIn('settings.json',names)
            self.assertTrue(all('sessions/' + sid + '.jsonl' in names for sid in recent))

    def test_sensitive_strings_and_nonfinite_data_are_not_persisted(self):
        sid=self.logs.start()
        data={'error':'i/o timeout rtsp://user:fixture-secret@192.168.50.20/onvif1',
              'url':'rtsp://user:fixture-secret@192.168.50.20/onvif1','password':'fixture-secret',
              'mode':'fixture-secret','time':float('nan'),'decoded':float('inf'),'ranges':[[0,1],[0,float('nan')]]}
        self.logs.record(sid,'upstream_failure',camera_id='camera',attempt_id='fixture-secret',data=data)
        self.logs.service('video','service_error',data)
        exported=self.logs.export()
        with zipfile.ZipFile(io.BytesIO(exported)) as archive:
            text=''.join(archive.read(n).decode() for n in archive.namelist())
        self.assertNotIn('fixture-secret',text)
        self.assertNotIn('rtsp://',text)
        self.assertNotIn('NaN',text)
        self.assertIn('timeout',text)
        self.assertEqual(metrics(data)['ranges'],[[0,1]])

    def test_periodic_samples_are_throttled_but_state_changes_are_immediate(self):
        with patch('session_logs.time.monotonic',return_value=1000):
            sid=self.logs.start()
            self.logs.record(sid,'sample',data={'ready':4,'paused':False,'time':1},sample=True)
            self.logs.record(sid,'sample',data={'ready':4,'paused':False,'time':2},sample=True)
            self.logs.record(sid,'sample',data={'ready':0,'paused':True},sample=True)
        records=[json.loads(line) for p in (self.root/'sessions').glob('*.jsonl') for line in p.read_text().splitlines()]
        self.assertEqual(len([r for r in records if r['event']=='sample']),2)

    def test_symlinks_do_not_redirect_logging(self):
        victim=Path(self.tmp.name)/'victim'; victim.write_text('keep')
        self.root.mkdir()
        (self.root/'services').mkdir()
        (self.root/'services'/'video.jsonl').symlink_to(victim)
        with self.assertRaises(OSError):self.logs.service('video','process_start')
        self.assertEqual(victim.read_text(),'keep')

    def test_service_output_is_classified_without_raw_credentials(self):
        base=Path(self.tmp.name)
        for name in ('service_runner.py','session_logs.py','platform_io.py','windows_service.py'):
            shutil.copy2(ROOT/'camera_local'/name,base/name)
        command=[sys.executable,str(base/'service_runner.py'),'video',sys.executable,'-c',
                 "print('WRN timeout rtsp://user:fixture-secret@192.168.50.20/onvif1',flush=True)"]
        result=subprocess.run(command,capture_output=True,timeout=5)
        self.assertEqual(result.returncode,0)
        text=(base/'logs/services/video.jsonl').read_text()
        self.assertNotIn('fixture-secret',text)
        self.assertIn('timeout',text)
        self.assertIn('process_start',text)
        self.assertIn('process_exit',text)

    def test_playback_context_is_bounded_and_scoped_to_attempt(self):
        from session_logs import classify_error
        self.assertEqual(classify_error('connectex: forbidden by its access permissions'), 'denied')
        data = dict(mode='fast', transport='mse', quality='leve', width=640, height=480, first_frame_ms=125)
        self.assertEqual(metrics(data), data)
        self.assertEqual(metrics(dict(mode='rtsp://secret', transport='invalid', quality='private',
                                      width=-1, height=1e9, first_frame_ms=True)), {})
        session = self.logs.start()
        for attempt in ('1234567890000', '1234567890001'):
            self.logs.record(session, 'sample', 'camera', attempt, data, sample=True)
        with zipfile.ZipFile(io.BytesIO(self.logs.export())) as archive:
            rows = [json.loads(line) for name in archive.namelist() if name.endswith('.jsonl')
                    for line in archive.read(name).splitlines()]
        samples = [row for row in rows if row['event']=='sample']
        self.assertEqual({row['attempt_id'] for row in samples}, {'1234567890000','1234567890001'})
        self.assertTrue(all(row['data']==data for row in samples))
