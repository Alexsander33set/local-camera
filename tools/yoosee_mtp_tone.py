#!/usr/bin/env python3
"""Send a fixed, quiet two-tone test over the observed Yoosee AMR talkback path.

Explicit experimental CLI, never starts a microphone or replays captured voice.
Requires the system libopencore-amrnb library. Transport ACKs do not prove sound.
"""
import argparse
import json
import math
from pathlib import Path
import secrets
import time

from yoosee_mtp_probe import Probe, Client, load_pairings, normalize, read
from yoosee_mtp_protocol import stream_control


from yoosee_audio import AmrEncoder, media_header, audio_format, microphone, audio_block, media_tlv


def tone_frames():
    encoder = AmrEncoder()
    try:
        # 0.5 s tone + 0.1 s silence, twice, at the app's announced 16 kHz.
        # Decoding as standard AMR-NB at 8 kHz would double duration/halve pitch.
        samples = []
        for frequency in (800, 1200):
            for i in range(8000):
                envelope = min(1, i / 320, (7999 - i) / 320)
                samples.append(round(3000 * envelope * math.sin(2 * math.pi * frequency * i / 16000)))
            samples.extend([0] * 1600)
        return [encoder.encode(samples[i:i + 160]) for i in range(0, len(samples), 160)]
    finally:
        encoder.close()


def transmit(session, frames):
    if len(frames) != 120:
        raise ValueError('Este diagnóstico aceita somente o teste fixo de 120 frames.')
    sequence = 0
    session.reliable_media(sequence, stream_control(session.stream, 6))
    sequence += 1
    def send(body):
        nonlocal sequence
        current = sequence
        sequence += 1
        session.reliable_media(current, media_tlv(body, session.key))
    microphone_started = False
    try:
        microphone_started = True  # Cleanup also when the start's ACK is lost.
        send(audio_format() + microphone(True, secrets.randbits(32)))
        start = time.monotonic()
        sent = 0
        for offset in range(0, len(frames), 7):
            target = start + offset / 100
            while time.monotonic() < target:
                session.receive()
            # A stalled link must not deliver a burst of stale sound.
            if time.monotonic() - target > .3:
                raise ValueError('Atraso excessivo no teste de áudio.')
            send(audio_block(frames[offset:offset + 7], int(time.monotonic() * 1000000)))
            sent += len(frames[offset:offset + 7])
        while time.monotonic() < start + 1.4:
            session.receive()
        session.result['audio_frames_acknowledged'] = sent
    finally:
        if microphone_started:
            # Never replace an earlier sequence's payload. CLOSE also runs on
            # the separate command channel if loss blocks ordered media delivery.
            try:
                send(microphone(False, secrets.randbits(32)))
                session.result['microphone_stop_acknowledged'] = True
            except (ValueError, OSError):
                session.result['microphone_stop_acknowledged'] = False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--camera', required=True)
    parser.add_argument('--send-tones', action='store_true', help='Emitir dois tons curtos no alto-falante da câmera')
    args = parser.parse_args()
    if not args.send_tones:
        parser.error('O teste sonoro exige --send-tones.')
    frames = tone_frames()  # Validate the local codec before opening the camera.
    camera = next((c for c in normalize(read(args.config))['cameras'] if c['id'] == args.camera), None)
    if camera is None:
        raise ValueError('Câmera não cadastrada.')
    profile = load_pairings(args.config.parent / 'yoosee-pairings.json').get(camera.get('yoosee_id', ''))
    if profile is None:
        raise ValueError('Câmera sem vínculo Yoosee local.')
    with Client(camera, profile) as client:
        session = Probe(client)
        try:
            result = session.run(lambda active: transmit(active, frames))
        except (ValueError, OSError):
            result = dict(session.result, error='O teste não confirmou todos os passos.')
    print(json.dumps(result, indent=2))
    return 0 if result.get('audio_frames_acknowledged') == 120 and result.get('microphone_stop_acknowledged') and result['close_acknowledged'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
