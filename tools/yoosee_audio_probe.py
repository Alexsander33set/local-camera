#!/usr/bin/env python3
"""Experimental Yoosee RTSP talkback. No microphone, cloud, or automatic retry.

Default: negotiate OPEN/CLOSE only. Optional short mono PCM WAV or silence.
Handshake verified on firmware 37.00.14; audible output is NOT yet verified.
See docs/yoosee-mobile-protocol.md for evidence and limitations.
"""
import argparse
import ipaddress
import json
from pathlib import Path
import re
import socket
import struct
import sys
import time
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'camera_local'))
from discovery import interfaces


def command(host, path, action, sequence):
    # The literal Content-length value is a firmware extension, not valid generic RTSP.
    return (f'USER_CMD_SET rtsp://{host}{path} RTSP/1.0\r\n'
            f'CSeq: {sequence}\r\nContent-length: strlen(Content-type)\r\n'
            f'Content-type: AudioCtlCmd:{action}\r\n\r\n').encode('ascii')


def response(sock, sequence):
    data = b''
    deadline = time.monotonic() + 3
    while b'\r\n\r\n' not in data:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or len(data) >= 4096:
            raise ValueError('Resposta RTSP incompleta ou excessiva.')
        sock.settimeout(remaining)
        block = sock.recv(4096 - len(data))
        if not block:
            raise ValueError('A câmera fechou a conexão.')
        data += block
    header, body = data.split(b'\r\n\r\n', 1)
    lines = header.decode('ascii').split('\r\n')
    if not re.fullmatch(r'RTSP/1\.0 200(?: .*|)', lines[0]):
        raise ValueError('A câmera não aceitou o comando (esperado RTSP 200).')
    fields = {}
    for line in lines[1:]:
        key, value = line.split(':', 1)
        key = key.lower()
        if key in fields:
            raise ValueError('Cabeçalho RTSP duplicado.')
        fields[key] = value.strip()
    if fields.get('cseq') != str(sequence) or fields.get('content-length', '0') != '0' or body:
        raise ValueError('Resposta incompatível com o perfil testado.')
    return 200


def frame(pcm):
    if len(pcm) != 320:
        raise ValueError('Cada frame requer 320 bytes de PCM.')
    return struct.pack('<BBH', 0x24, 2, 332) + bytes(12) + pcm


def load_wav(path, gain):
    with wave.open(str(path), 'rb') as wav:
        rate = wav.getframerate()
        if (wav.getnchannels() != 1 or wav.getsampwidth() != 2 or
                wav.getcomptype() != 'NONE' or rate not in (8000, 16000)):
            raise ValueError('Use WAV PCM s16le mono, 8000 ou 16000 Hz.')
        if not 0 < wav.getnframes() <= rate * 30:
            raise ValueError('O WAV deve ter entre 0 e 30 segundos.')
        pcm = wav.readframes(wav.getnframes())
    # Fixed low default gain; do not change camera volume persistently.
    samples = struct.unpack('<' + 'h' * (len(pcm) // 2), pcm)
    return rate, struct.pack('<' + 'h' * len(samples), *(round(v * gain) for v in samples))


def exchange(host, port=554, path='/onvif0', pcm=b'', rate=8000):
    if rate not in (8000, 16000) or len(pcm) % 2 or len(pcm) > rate * 2 * 30:
        raise ValueError('Formato ou duração de áudio inválidos.')
    if path not in ('/onvif0', '/onvif1') or not 1 <= port <= 65535:
        raise ValueError('Destino inválido.')
    ipaddress.IPv4Address(host)  # Prevent protocol/header injection.
    report = {'open': False, 'close': False, 'frames_sent': 0,
              'sample_rate': rate, 'audible_output_verified': False}
    with socket.create_connection((host, port), timeout=3) as sock:
        sock.settimeout(3)
        try:
            sock.sendall(command(host, path, 'OPEN', 8))
            response(sock, 8)
            report['open'] = True
            started = time.monotonic()
            for offset in range(0, len(pcm), 320):
                delay = started + offset / (rate * 2) - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                sock.sendall(frame(pcm[offset:offset+320].ljust(320, b'\x00')))
                report['frames_sent'] += 1
            # Let the last frame drain before CLOSE; no unbounded queue or burst.
            if pcm:
                delay = started + report['frames_sent'] * 160 / rate - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
        finally:
            # Attempt CLOSE even if OPEN or a send failed, then close the TCP socket.
            sock.settimeout(3)
            try:
                sock.sendall(command(host, '/onvif1', 'CLOSE', 10))
                response(sock, 10)
                report['close'] = True
            except (OSError, ValueError, UnicodeError):
                report['close'] = False
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host', help='IPv4 da câmera na LAN atual')
    parser.add_argument('--port', type=int, default=554)
    parser.add_argument('--path', choices=['/onvif0', '/onvif1'], default='/onvif0')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--wav', type=Path, help='WAV mono s16le, até 30 s; produz som')
    group.add_argument('--silence-ms', type=int, help='Envia PCM zero por 1 a 1000 ms')
    parser.add_argument('--rate', type=int, choices=[8000,16000], default=8000,
                        help='Taxa para silêncio; WAV usa a própria taxa')
    parser.add_argument('--gain', type=float, default=.25, help='Ganho do WAV, 0 a 1 (padrão 0.25)')
    args = parser.parse_args()
    address = ipaddress.IPv4Address(args.host)
    if not any(address in ipaddress.ip_network(i['network']) and
               address not in (ipaddress.ip_network(i['network']).network_address,
                               ipaddress.ip_network(i['network']).broadcast_address,
                               ipaddress.ip_address(i['address'])) for i in interfaces()):
        raise ValueError('Escolha uma câmera IPv4 em uma LAN privada diretamente conectada.')
    if not 0 <= args.gain <= 1:
        raise ValueError('Ganho deve estar entre 0 e 1.')
    pcm, rate = b'', args.rate
    if args.wav:
        rate, pcm = load_wav(args.wav, args.gain)
    elif args.silence_ms is not None:
        if not 1 <= args.silence_ms <= 1000:
            raise ValueError('Silêncio limitado a 1–1000 ms.')
        pcm = bytes((rate * args.silence_ms // 1000) * 2)
    result = exchange(args.host, args.port, args.path, pcm, rate)
    print(json.dumps(result))
    return 0 if result['open'] and result['close'] else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, EOFError, wave.Error) as exc:
        sys.exit(f'Falha no teste: {exc}')
