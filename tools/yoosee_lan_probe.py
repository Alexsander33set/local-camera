#!/usr/bin/env python3
"""Discover Yoosee cameras on one selected LAN without sending credentials."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'camera_local'))
from discovery import interfaces
from yoosee_discovery import make_probe, parse_reply
from yoosee_discovery import discover as discover_selected


def discover(interface_name, timeout=4):
    selected = next((i for i in interfaces() if i['name'] == interface_name), None)
    if selected is None:
        raise ValueError('Escolha uma interface IPv4 privada ativa: --list-interfaces')
    return discover_selected(selected, timeout)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--list-interfaces', action='store_true')
    parser.add_argument('--interface', help='Interface da LAN, por exemplo enp4s0')
    parser.add_argument('--timeout', type=float, default=4)
    args = parser.parse_args()
    if not args.list_interfaces and not args.interface:
        parser.error('Informe --interface ou --list-interfaces')
    try:
        result = interfaces() if args.list_interfaces else discover(args.interface, args.timeout)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Falha na descoberta: {exc}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
