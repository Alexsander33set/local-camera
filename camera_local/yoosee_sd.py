"""Read-only SD V2 directory queries; playback and changes are not implemented."""
import struct

DAY_MS = 86_400_000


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
