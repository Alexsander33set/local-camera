"""AMR encoding and observed Yoosee media framing; audio stays in memory."""
import ctypes
import ctypes.util
import os
from pathlib import Path
import struct
from functools import lru_cache
from yoosee_protocol import rc5_encrypt, rc5_schedule

@lru_cache(maxsize=1)
def available():
    return bool(library())

def library():
    if os.name == 'nt':
        dll = Path(__file__).with_name('libopencore-amrnb-0.dll')
        return str(dll) if dll.is_file() else None
    return ctypes.util.find_library('opencore-amrnb')

class AmrEncoder:
    def __init__(self):
        name = library()
        if not name:
            raise ValueError('libopencore-amrnb não está disponível.')
        self.lib = ctypes.CDLL(name)
        self.lib.Encoder_Interface_init.argtypes = [ctypes.c_int]
        self.lib.Encoder_Interface_init.restype = ctypes.c_void_p
        self.lib.Encoder_Interface_Encode.argtypes = [ctypes.c_void_p, ctypes.c_int,
            ctypes.POINTER(ctypes.c_short), ctypes.POINTER(ctypes.c_ubyte), ctypes.c_int]
        self.lib.Encoder_Interface_Encode.restype = ctypes.c_int
        self.lib.Encoder_Interface_exit.argtypes = [ctypes.c_void_p]
        self.lib.Encoder_Interface_exit.restype = None
        self.state = self.lib.Encoder_Interface_init(0)
        if not self.state:
            raise ValueError('Falha ao iniciar o codificador AMR.')

    def encode(self, samples):
        if not self.state or len(samples) != 160 or any(not -32768 <= s <= 32767 for s in samples):
            raise ValueError('Bloco PCM inválido.')
        source = (ctypes.c_short * 160)(*samples)
        output = (ctypes.c_ubyte * 64)()
        size = self.lib.Encoder_Interface_Encode(self.state, 7, source, output, 0)
        if size != 32 or output[0] != 0x3c:
            raise ValueError('Formato AMR inesperado.')
        return bytes(output[:size])

    def close(self):
        if self.state:
            self.lib.Encoder_Interface_exit(self.state)
            self.state = None


def media_header(kind, flags=0):
    raw = bytearray(28)
    raw[:4] = b'\xff\xff\xff\x88'
    raw[4:6] = bytes((flags, kind))
    return raw


def audio_format():
    raw = media_header(1, 2)
    # Reproduce the observed app announcement, not a general AMR sample-rate claim.
    struct.pack_into('<BBBBIH', raw, 8, 5, 0, 0, 1, 16000, 160)
    return raw


def microphone(enabled, stamp):
    if type(enabled) is not bool:
        raise ValueError('Estado de microfone inválido.')
    raw = media_header(3)
    struct.pack_into('<H', raw, 6, 9)
    return raw + b'\0\x32\0\0' + struct.pack('<I', stamp) + bytes((enabled,))


def audio_block(frames, timestamp_us):
    if not 1 <= len(frames) <= 7 or any(len(f) != 32 or f[0] != 0x3c for f in frames):
        raise ValueError('Blocos AMR incompatíveis.')
    raw = media_header(0)
    struct.pack_into('<H', raw, 6, len(frames))
    struct.pack_into('<Q', raw, 20, timestamp_us)
    return raw + struct.pack('<' + 'H' * len(frames), *(len(f) for f in frames)) + b''.join(frames)


def media_tlv(body, key):
    if len(key) != 8 or not 28 <= len(body) <= 1400:
        raise ValueError('Mídia MTP inválida.')
    encrypted = bytearray(body)
    table = rc5_schedule(key)
    for offset in range(0, len(body) // 8 * 8, 8):
        encrypted[offset:offset + 8] = rc5_encrypt(body[offset:offset + 8], table)
    return b'\x04\x02' + struct.pack('<H', len(body) + 4) + encrypted
