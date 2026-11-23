import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import wave

spec = importlib.util.spec_from_file_location('yoosee_audio_probe', Path(__file__).resolve().parents[1] / 'tools/yoosee_audio_probe.py')
audio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audio)


class Socket:
    def __init__(self, reply=b'RTSP/1.0 200 OK\r\nCSeq: 8\r\nContent-Length: 0\r\n\r\n'):
        self.reply = reply
        self.sent = []
        self.closed = False
    def __enter__(self): return self
    def __exit__(self, *args): self.closed = True
    def settimeout(self, timeout): pass
    def sendall(self, data): self.sent.append(data)
    def recv(self, length):
        if self.sent[-1].startswith(b'USER_CMD_SET') and b'CLOSE' in self.sent[-1]:
            return b'RTSP/1.0 200 OK\r\nCSeq: 10\r\nContent-Length: 0\r\n\r\n'
        return self.reply


class AudioProbeTests(unittest.TestCase):
    def test_profile_and_little_endian_frames_then_close(self):
        sock = Socket()
        with patch.object(audio.socket, 'create_connection', return_value=sock):
            result = audio.exchange('192.168.50.20', pcm=bytes(322))
        self.assertEqual(result['frames_sent'], 2)
        self.assertTrue(result['open'] and result['close'] and sock.closed)
        self.assertFalse(result['audible_output_verified'])
        self.assertIn(b'Content-length: strlen(Content-type)', sock.sent[0])
        self.assertEqual(sock.sent[1][:16], b'\x24\x02\x4c\x01' + bytes(12))
        self.assertEqual(len(sock.sent[2]),336)
        self.assertIn(b'AudioCtlCmd:CLOSE',sock.sent[-1])

    def test_failed_open_sends_no_audio_and_still_attempts_close(self):
        for reply in (b'', b'RTSP/1.0 401 Unauthorized\r\nCSeq: 8\r\n\r\n',
                      b'RTSP/1.0 200 OK\r\nCSeq: 9\r\n\r\n',
                      b'RTSP/1.0 200 OK\r\nCSeq: 8\r\nContent-Length: 10\r\n\r\n'):
            sock = Socket(reply)
            with patch.object(audio.socket,'create_connection',return_value=sock):
                with self.assertRaises(ValueError): audio.exchange('192.168.50.20',pcm=bytes(320))
            self.assertEqual(len(sock.sent),2)
            self.assertIn(b'CLOSE',sock.sent[-1]); self.assertTrue(sock.closed)

    def test_duration_limit_and_malformed_destination_precede_network(self):
        with patch.object(audio.socket, 'create_connection') as connect:
            for params in ({'pcm':b'x'}, {'pcm':bytes(8000*2*31)}, {'path':'/onvif1\r\n'}, {'rate':44100}):
                with self.assertRaises(ValueError): audio.exchange('192.168.50.20',**params)
            with self.assertRaises(ValueError): audio.exchange('192.168.50.20\r\n')
            connect.assert_not_called()

    def test_wav_validation_and_gain(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'fixture.wav'
            with wave.open(str(path),'wb') as wav:
                wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
                wav.writeframes(struct.pack('<hh',1000,-1000))
            rate,pcm=audio.load_wav(path,.25)
            self.assertEqual(rate,16000)
            self.assertEqual(struct.unpack('<hh',pcm),(250,-250))
            with wave.open(str(path),'wb') as wav:
                wav.setnchannels(2); wav.setsampwidth(2); wav.setframerate(16000)
                wav.writeframes(bytes(320))
            with self.assertRaises(ValueError): audio.load_wav(path,.25)
