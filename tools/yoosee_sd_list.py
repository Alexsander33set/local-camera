#!/usr/bin/env python3
"""List one read-only SD directory page using an existing local camera pairing."""
import argparse
import datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'camera_local'))
from catalog import normalize
from settings import read
from yoosee_control import Client, load_pairings
from yoosee_sd import list_page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--camera', required=True, help='ID interno do cadastro, não o ID Yoosee')
    parser.add_argument('--date', type=datetime.date.fromisoformat, required=True, help='YYYY-MM-DD')
    parser.add_argument('--timezone', default='America/Sao_Paulo', help='Fuso dos limites do dia para arquivos')
    parser.add_argument('--dates', action='store_true', help='Listar dias do mês; datas do dispositivo usam UTC')
    parser.add_argument('--page', type=int, default=0)
    args = parser.parse_args()
    from zoneinfo import ZoneInfo
    zone = datetime.timezone.utc if args.dates else ZoneInfo(args.timezone)
    day = args.date.replace(day=1) if args.dates else args.date
    start = datetime.datetime.combine(day, datetime.time(), zone)
    end = ((start.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
           if args.dates else start + datetime.timedelta(days=1))
    camera = next((c for c in normalize(read(args.config))['cameras'] if c['id'] == args.camera), None)
    if camera is None:
        raise ValueError('Câmera não cadastrada.')
    profile = load_pairings(args.config.parent/'yoosee-pairings.json').get(camera.get('yoosee_id', ''))
    if profile is None:
        raise ValueError('Câmera sem vínculo Yoosee local.')
    with Client(camera, profile) as client:
        result = list_page(client, int(start.timestamp()*1000), int(end.timestamp()*1000)-1, args.page, args.dates)
    for entry in result['entries']:
        entry['start'] = datetime.datetime.fromtimestamp(entry['start_ms']/1000, zone).isoformat()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
