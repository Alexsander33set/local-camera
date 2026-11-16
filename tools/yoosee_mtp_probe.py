#!/usr/bin/env python3
"""Open and close a fresh, bounded Yoosee LAN media session without sending audio.

Experimental diagnostic for the observed camera profile, not a streaming client.
Uses the existing private pairing and fresh random session/link/stream values;
no reference capture, microphone, audio export, or cloud connection is needed.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'camera_local'))
from catalog import normalize
from settings import read
from yoosee_control import Client, load_pairings


from yoosee_mtp import calling, Session as Probe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--camera', required=True, help='ID interno do cadastro')
    args = parser.parse_args()
    try:
        camera = next((c for c in normalize(read(args.config))['cameras'] if c['id'] == args.camera), None)
        if camera is None:
            raise ValueError('Câmera não cadastrada.')
        profile = load_pairings(args.config.parent / 'yoosee-pairings.json').get(camera.get('yoosee_id', ''))
        if profile is None:
            raise ValueError('Câmera sem vínculo Yoosee local.')
        with Client(camera, profile) as client:
            result = Probe(client).run()
    except (OSError, ValueError):
        print(json.dumps({'error': 'O diagnóstico não concluiu a sessão local.'}, ensure_ascii=False))
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result['accepted'] and result['close_acknowledged'] else 1


if __name__ == '__main__':
    sys.exit(main())
