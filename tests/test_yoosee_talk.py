import base64
from pathlib import Path
import sys
import json
import struct
import time
import unittest
from unittest.mock import Mock, patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "camera_local"), str(Path(__file__).resolve().parents[1] / "tools")]
import yoosee_talk as talk
from yoosee_audio import audio_format, audio_block, microphone, media_tlv
from yoosee_mtp_capture import media_tlv as decrypt_media, media_metadata


class TalkTests(unittest.TestCase):
    def test_serialization_matches_observed_audio_blocks_and_state_changes(self):
        key = b'12345678'
        frame = b'\x3c' + bytes(31)
        raw = media_tlv(audio_block([frame] * 7, 123456), key)
        self.assertEqual(len(raw), 270)
        decoded = decrypt_media(raw, key)
        self.assertEqual(struct.unpack_from('<Q', decoded, 20)[0], 123456)
        self.assertEqual(media_metadata(decoded)[0]['frames'], 7)
        self.assertEqual(len(media_tlv(audio_format() + microphone(True, 9), key)), 69)
        self.assertFalse(media_metadata(microphone(False, 9))[0]['enabled'])
        with self.assertRaises(ValueError): audio_block([frame] * 8, 0)
        with self.assertRaises(ValueError): microphone(1, 0)

    def test_queue_bounds_sequence_and_expired_session(self):
        session = talk.Talk({'id': 'camera'}, {})
        pcm = base64.b64encode(bytes(talk.CHUNK_BYTES)).decode()
        for i in range(3): session.feed(i, pcm)
        with self.assertRaisesRegex(ValueError, 'atrasado'): session.feed(3, pcm)
        self.assertTrue(session.stop_event.is_set())
        other = talk.Talk({'id': 'camera'}, {})
        with self.assertRaisesRegex(ValueError, 'Sequência'): other.feed(1, pcm)
        for value in ('***', base64.b64encode(b'x').decode(), 10):
            with self.assertRaises(ValueError): talk.Talk({}, {}).feed(0, value)

    def test_session_token_camera_and_single_session_enforced(self):
        service = talk.TalkService()
        service.active = session = talk.Talk({'id': 'camera'}, {})
        for body in ({'id': 'camera', 'session': 'wrong'}, {'id': 'other', 'session': session.token}):
            with self.assertRaises(ValueError): service.action(dict(body, action='stop'))
        with self.assertRaises(BlockingIOError): service.start({'id': 'other'}, {})
        with patch.object(session, 'stop', return_value={'ok': True}) as stop:
            service.action({'id': 'camera', 'session': session.token, 'action': 'stop'})
            stop.assert_called_once()

    def exercise_worker(self, stale=False, fail=False):
        instance = talk.Talk({'id': 'camera'}, {})
        instance.queue.put((time.monotonic() - (1 if stale else 0), bytes(talk.CHUNK_BYTES)))
        encoded = b'\x3c' + bytes(31)
        encoder = Mock(); encoder.encode.return_value = encoded
        client = Mock(); client.__enter__ = Mock(return_value=client); client.__exit__ = Mock(return_value=False)
        sent = []
        class FakeSession:
            def __init__(self, _):
                self.key = b'12345678'; self.stream = 84
                self.result = {'accepted': True, 'close_acknowledged': False}
            def run(self, action):
                try: action(self)
                finally: self.result['close_acknowledged'] = True
            def reliable_media(self, sequence, body):
                sent.append((sequence, body))
                if sequence == 2:
                    instance.stop_event.set()
                    if fail: raise ValueError('Lost ACK')
            def receive(self):
                instance.stop_event.set()
        with patch.object(talk, 'Client', return_value=client), patch.object(talk, 'Session', FakeSession), patch.object(talk, 'AmrEncoder', return_value=encoder):
            instance.run()
        self.assertTrue(instance.finished.is_set())
        self.assertTrue(instance.result['close_acknowledged'])
        self.assertTrue(instance.queue.empty())
        encoder.close.assert_called_once()
        self.assertEqual(len(set(n for n, _ in sent)), len(sent))
        final = media_metadata(decrypt_media(sent[-1][1], b'12345678'))
        self.assertEqual(final, [{'event': 'microphone', 'enabled': False}])
        return instance, sent

    def test_worker_sends_audio_then_stop_and_releases_resources(self):
        instance, sent = self.exercise_worker()
        self.assertEqual(len(sent), 4)
        self.assertFalse(instance.error)

    def test_worker_stops_on_idle_and_on_maximum_duration(self):
        for feed_audio in (False, True):
            with self.subTest(feed_audio=feed_audio):
                instance = talk.Talk({'id': 'camera'}, {})
                clock = [100.0]
                encoder = Mock(); encoder.encode.return_value = b'\x3c' + bytes(31)
                client = Mock(); client.__enter__ = Mock(return_value=client); client.__exit__ = Mock(return_value=False)
                sent = []
                class FakeSession:
                    def __init__(self, _):
                        self.key = b'12345678'; self.stream = 84
                        self.result = {'accepted': True, 'close_acknowledged': False}
                    def run(self, action):
                        try: action(self)
                        finally: self.result['close_acknowledged'] = True
                    def reliable_media(self, sequence, body):
                        sent.append(body)
                    def receive(self):
                        clock[0] += .1
                        if feed_audio:
                            instance.queue.put((clock[0], bytes(talk.CHUNK_BYTES)))
                with patch.object(talk, 'Client', return_value=client), patch.object(talk, 'Session', FakeSession), patch.object(talk, 'AmrEncoder', return_value=encoder), patch.object(talk.time, 'monotonic', side_effect=lambda:clock[0]):
                    instance.run()
                self.assertTrue(instance.finished.is_set())
                elapsed = clock[0] - 100
                self.assertGreaterEqual(elapsed, 15 if feed_audio else 1.2)
                self.assertLess(elapsed, 15.2 if feed_audio else 1.4)
                final = media_metadata(decrypt_media(sent[-1], b'12345678'))
                self.assertEqual(final, [{'event': 'microphone', 'enabled': False}])

    def test_stale_audio_is_discarded_and_failed_send_still_stops(self):
        instance, sent = self.exercise_worker(stale=True)
        self.assertEqual(len(sent), 3)
        self.assertTrue(instance.error)
        instance, sent = self.exercise_worker(fail=True)
        self.assertTrue(instance.error)
        self.assertEqual([s for s, _ in sent], [0, 1, 2, 3])


if __name__ == '__main__': unittest.main()
