import io
from pathlib import Path
import struct
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from recordings import Job, Recordings, inspect_mp4
from yoosee_recording import FileStream, OrderedMessages, RecordingError, RecordingSession, MAX_FILE_BYTES
from yoosee_mtp_protocol import Segment, segments
from yoosee_protocol import decode_mode1
from test_yoosee_mtp import encrypt_media, PROFILE


def box(kind, data=b''):
    return struct.pack('>I4s', len(data) + 8, kind) + data


def mp4():
    description = box(b'stsd', bytes(4) + struct.pack('>I', 2) + box(b'avc1') + box(b'mp4a'))
    for kind in (b'stbl', b'minf', b'mdia', b'trak', b'moov'):
        description = box(kind, description)
    return box(b'ftyp', b'isom' + bytes(8)) + box(b'mdat', b'fixture') + description


def message(kind, payload):
    header = bytearray(28); header[:4] = b'\xff\xff\xff\x88'; header[5] = kind
    struct.pack_into('<H', header, 6, len(payload))
    return bytes(header) + payload


def info(stamp=1000, total=None, name=b'../../untrusted.mp4'):
    total = len(mp4()) if total is None else total
    return message(3, bytes([0, 19]) + bytes(6) + struct.pack('<QIIH', stamp, total, total, len(name)) + name)


def segment(sequence, fragment, payload=b'x'):
    return Segment(42, 81, fragment, 128, 0, sequence, 0, payload)


class RecordingProtocolTests(unittest.TestCase):
    def test_reorders_fragments_and_acknowledges_duplicates_once(self):
        window = OrderedMessages()
        self.assertEqual(window.push(segment(1, 0, b'b')), (True, []))
        self.assertEqual(window.push(segment(0, 1, b'a')), (True, [b'ab']))
        self.assertEqual(window.push(segment(0, 1, b'a')), (True, []))
        self.assertEqual(window.push(segment(130, 0)), (False, []))
        self.assertEqual(window.next, 2)

    def test_fragment_limits_and_broken_countdown_fail(self):
        for item in (segment(0, 128), segment(0, 0, bytes(2042))):
            with self.assertRaises(RecordingError): OrderedMessages().push(item)
        window = OrderedMessages(); window.push(segment(0, 2))
        with self.assertRaises(RecordingError): window.push(segment(1, 0))

    def test_incremental_stream_across_every_boundary(self):
        output = io.BytesIO(); stream = FileStream(1000, output)
        raw = info() + message(4, mp4())
        for value in raw: stream.feed(bytes([value]))
        self.assertTrue(stream.complete)
        self.assertEqual(output.getvalue(), mp4())
        self.assertEqual(stream.buffer, b'')

    def test_rejects_wrong_identity_oversize_unannounced_and_extra_data(self):
        for raw in (info(stamp=999), info(total=MAX_FILE_BYTES+1), message(4, mp4()),
                    info() + info(), info() + message(4, mp4() + b'x'), bytes(131073)):
            with self.subTest(length=len(raw)), self.assertRaises(RecordingError):
                FileStream(1000, io.BytesIO()).feed(raw)
        stream = FileStream(1000, io.BytesIO()); stream.feed(info() + message(4, mp4()[:-1]))
        self.assertFalse(stream.complete)

    def test_session_download_handshake_and_encrypted_stream(self):
        client = Mock(); client.profile = PROFILE; client.device_id = 789
        client.sock.getsockname.return_value = ('192.168.50.10', 12345)
        session = RecordingSession(client, 1000, io.BytesIO())
        raw = decode_mode1(session.call, PROFILE['id_key'])
        self.assertEqual(struct.unpack_from('<II', raw, 136), (6, 1))
        self.assertEqual(raw[144:176], struct.pack('<QI', 1000, 0) + bytes(20))
        session.control(1, 0)
        control = segments(client.sock.sendto.call_args.args[0])[0].payload
        self.assertEqual(struct.unpack_from('<II', control, 16), (6, 1))
        self.assertEqual(control[24:56], raw[144:176])
        raw = info() + message(4, mp4())
        for n in range(0, len(raw), 33):
            packet = bytearray(encrypt_media(raw[n:n+33], session.key)); packet[1] = 1
            session.on_message(session.link, bytes(packet))
        self.assertTrue(session.file.complete)
        with self.assertRaises(RecordingError): session.on_message(session.command, bytes(packet))

    def test_session_cancellation_and_incomplete_rejection(self):
        client = Mock(); client.profile = PROFILE; client.device_id = 789
        client.sock.getsockname.return_value = ('192.168.50.10', 12345)
        session = RecordingSession(client, 1000, io.BytesIO(), cancelled=lambda:True)
        with patch.object(session, 'run', side_effect=lambda callback:callback(session)), patch.object(session, 'reliable_media'):
            with self.assertRaisesRegex(RecordingError, 'cancelada'): session.download()
        with patch.object(session, 'run', return_value={'accepted':True}):
            with self.assertRaisesRegex(RecordingError, 'incompleto'): session.download()


class RecordingCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.service = Recordings(self.root/'cache')
        self.camera = {'id':'camera', 'host':'192.168.50.20', 'yoosee_id':'789'}
        self.entry = {'start_ms':1000, 'duration_ms':66000, 'type':'fixture'}

    def test_mp4_completeness_codec_and_box_limits(self):
        self.assertEqual(inspect_mp4(io.BytesIO(mp4()))['codecs'], ['avc1','mp4a'])
        for raw in (mp4()[:-1], box(b'ftyp', bytes(16)), mp4()+b'x',
                    box(b'ftyp', bytes(16))+struct.pack('>I4sQ', 1, b'moov', 2**63)):
            with self.assertRaises(RecordingError): inspect_mp4(io.BytesIO(raw))

    def test_selection_expiry_camera_identity_and_bounded_listing(self):
        token = self.service.remember(self.camera, [self.entry])[0]['recording_id']
        for camera, selected in (({**self.camera, 'host':'192.168.50.21'}, token), (self.camera, '../file'), (self.camera, 1000)):
            with self.assertRaises(ValueError): self.service.start(camera, {}, selected)
        with patch('recordings.time.monotonic', return_value=time.monotonic()+601):
            with self.assertRaises(ValueError): self.service.start(self.camera, {}, token)
        self.service.remember(self.camera, [self.entry]*205)
        self.assertEqual(len(self.service.entries), 200)

    def ready_job(self):
        self.service.prepare()
        job = Job(self.camera, {}, self.entry, self.service.directory)
        job.path.write_bytes(mp4()); job.total = len(mp4()); job.state = 'ready'; job.finished.set()
        self.service.job = job
        return job

    def test_file_access_scoping_release_and_expiry(self):
        job = self.ready_job()
        self.assertEqual(self.service.directory.stat().st_mode & 0o777, 0o700)
        for body in ({'job':job.id,'action':'status'}, {'job':job.id,'id':'other','action':'cancel'}):
            with self.assertRaises(ValueError): self.service.action(body)
        for key in ('../settings.json', 'wrong'):
            with self.assertRaises(ValueError): self.service.open_file(key)
        stream, size, filename = self.service.open_file(job.id)
        with stream: self.assertEqual(stream.read(), mp4())
        self.assertEqual(size, len(mp4())); self.assertTrue(filename.endswith('Z.mp4'))
        self.service.action({'id':'camera','job':job.id,'action':'release'})
        self.assertFalse(job.path.exists())
        with self.assertRaises(ValueError): self.service.open_file(job.id)
        job = self.ready_job(); job.lease -= 16; self.service.cleanup()
        self.assertFalse(job.path.exists())

    def test_rejects_symlink_and_size_mismatch_and_cleans_only_own_files(self):
        directory = self.service.directory; directory.mkdir()
        stale = directory/('a'*32+'.part'); stale.write_bytes(b'private')
        keep = directory/'user.mp4'; keep.write_bytes(b'keep')
        self.service.prepare(); self.assertFalse(stale.exists()); self.assertTrue(keep.exists())
        job = self.ready_job(); job.path.unlink(); job.path.symlink_to(keep)
        with self.assertRaises(OSError): self.service.open_file(job.id)
        job.path.unlink(); job.path.write_bytes(b'truncated')
        with self.assertRaises(ValueError): self.service.open_file(job.id)
        link = self.root/'link'; link.symlink_to(directory, target_is_directory=True)
        with self.assertRaises(ValueError): Recordings(link).prepare()

    def test_worker_failure_removes_partial_and_secrets(self):
        self.service.prepare(); job = Job(self.camera, {'secret':'fixture'}, self.entry, self.service.directory)
        def fail():
            job.partial.write_bytes(b'partial')
            raise RecordingError('private diagnostic')
        with patch('recordings.Client'), patch('recordings.RecordingSession') as session:
            session.return_value.download.side_effect = fail
            job.run()
        self.assertEqual(job.state, 'error'); self.assertIsNone(job.profile)
        self.assertTrue(job.finished.is_set()); self.assertFalse(job.partial.exists()); self.assertFalse(job.path.exists())
        self.assertNotIn('private', job.snapshot()['error'])

    def test_worker_publishes_complete_file_and_reset_cancels(self):
        self.service.prepare(); job = Job(self.camera, {}, self.entry, self.service.directory)
        self.service.job = job
        def factory(client, stamp, output, cancel, progress):
            def download():
                output.write(mp4()); progress(len(mp4()), len(mp4()))
            return Mock(download=download)
        with patch('recordings.Client'), patch('recordings.RecordingSession', side_effect=factory): job.run()
        self.assertEqual(job.state, 'ready'); self.assertTrue(job.path.exists())
        self.assertEqual(job.path.stat().st_mode & 0o777, 0o600)
        self.service.reset(); self.assertFalse(job.path.exists())
