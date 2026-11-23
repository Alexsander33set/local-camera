"""Read-only SD V2 directory queries."""
import struct
import time

DAY_MS = 86_400_000
TIMELINE_PAGE_LIMIT = 60


def parse_page(payload, dates=False):
    if len(payload) < 26 or payload[0] != 2:
        raise ValueError('Formato da listagem SD não compatível.')
    package, page, pages, count, base, type_count = struct.unpack_from('<IIIIQB', payload, 1)
    # A deliberately small page avoids multi-datagram assembly in this profile.
    if (package != 0xffffffff or count > 50 or type_count > 16
            or len(payload) != 26 + 17 * type_count + 9 * count
            or pages > 100000 or page >= max(1, pages) or base >= 2**53):
        raise ValueError('Listagem SD incompleta ou fora dos limites suportados.')
    names = []
    for i in range(type_count):
        raw = payload[26 + 17*i:26 + 17*(i+1)].split(b'\0', 1)[0]
        # Firmware values are rendered as text, never markup or local file paths.
        names.append(raw.decode('utf-8', errors='replace'))
    entries = []
    for i in range(count):
        offset, duration, kind = struct.unpack_from('<IIB', payload, 26 + 17*type_count + 9*i)
        if not dates and kind >= type_count:
            raise ValueError('Tipo de gravação SD inválido.')
        if base + offset + duration >= 2**53:
            raise ValueError('Horário SD inválido.')
        entries.append({'start_ms': base + offset} if dates else {
            'start_ms': base + offset, 'duration_ms': duration,
            'end_ms': base + offset + duration, 'type': names[kind]})
    return {'page': page, 'pages': pages, 'count': count, 'entries': entries}


def list_page(client, start_ms, end_ms, page=0, dates=False):
    if (any(type(n) is not int for n in (start_ms, end_ms, page))
            or not 0 <= start_ms <= end_ms < 2**53
            or end_ms - start_ms >= DAY_MS * (32 if dates else 1)
            or not 0 <= page < 100000 or type(dates) is not bool):
        raise ValueError('Intervalo ou página SD inválidos (máximo um dia para arquivos, 32 para datas).')
    command = 18 if dates else 16
    body = struct.pack('<BQQII', 2, start_ms, end_ms, 50, page) + bytes(18)
    def accept(received_command, payload):
        if received_command == 255:
            raise ValueError('A câmera recusou a consulta do SD.')
        if received_command != command:
            return None
        result = parse_page(payload, dates)
        if result['page'] != page:
            return None
        return result
    return client.exchange(0, command, body, accept)


def list_timeline(client, start_ms, end_ms):
    if (type(start_ms) is not int or type(end_ms) is not int
            or not 0 <= start_ms <= end_ms < 2**53 or end_ms - start_ms >= 2 * DAY_MS):
        raise ValueError('Intervalo da linha do tempo inválido.')
    entries = {}
    pages_read = 0
    deadline = time.monotonic() + 15

    def add(result):
        for entry in result['entries']:
            if entry['start_ms'] <= end_ms and entry['end_ms'] > max(start_ms, entry['start_ms']):
                entries[entry['start_ms'], entry['type']] = entry

    if start_ms:
        # The camera lists by start time. Its newest previous files can span midnight.
        add(list_page(client, max(0, start_ms - DAY_MS), start_ms - 1))
    for start in range(start_ms, end_ms + 1, DAY_MS):
        end = min(start + DAY_MS - 1, end_ms)
        result = list_page(client, start, end)
        pages = max(1, result['pages'])
        if pages_read + pages > TIMELINE_PAGE_LIMIT:
            raise ValueError('Há muitos arquivos neste dia. Use a lista de gravações para consultar por página.')
        add(result)
        for page in range(1, pages):
            if time.monotonic() >= deadline:
                raise ValueError('A consulta da linha do tempo demorou demais. Tente novamente.')
            result = list_page(client, start, end, page)
            if result['pages'] != pages:
                raise ValueError('A lista do cartão mudou durante a consulta. Tente novamente.')
            add(result)
        pages_read += pages
    return {'entries': sorted(entries.values(), key=lambda entry: entry['start_ms'])}


def list_calendar(client, day_starts):
    if (not isinstance(day_starts, list) or not 2 <= len(day_starts) <= 32
            or any(type(start) is not int or not 0 <= start < 2**53 for start in day_starts)
            or any(not 0 < end - start < 2 * DAY_MS for start, end in zip(day_starts, day_starts[1:]))):
        raise ValueError('Datas do calendário inválidas.')

    def latest_end(start, end):
        entries = list_page(client, start, end)['entries']
        return max((entry['end_ms'] for entry in entries
                    if start <= entry['start_ms'] <= end and entry['end_ms'] > entry['start_ms']), default=0)

    # The firmware's date index uses UTC days. Check files against the browser's
    # local day boundaries, including files which start before midnight.
    entries = []
    deadline = time.monotonic() + 15
    previous_end = 0
    if day_starts[0]:
        previous_end = latest_end(max(0, day_starts[0] - DAY_MS), day_starts[0] - 1)
    for start, end in zip(day_starts, day_starts[1:]):
        covered_end = previous_end if previous_end > start else 0
        for first in range(start, end, DAY_MS):
            if time.monotonic() >= deadline:
                raise ValueError('A consulta do calendário demorou demais. Tente novamente.')
            covered_end = max(covered_end, latest_end(first, min(first + DAY_MS, end) - 1))
        if covered_end:
            entries.append({'start_ms': start})
        previous_end = covered_end
    return {'entries': entries}
