"""Credential-free connectivity checks against an explicitly registered camera."""
import socket
import threading
import time

LOCK = threading.Lock()
CACHE = {}


def check(camera):
    key = (camera['host'], camera['rtsp_port'])
    with LOCK:
        previous = CACHE.get(key)
        if previous and time.monotonic() - previous[0] < 10:
            return previous[1]
        # Serialize and bound diagnostic activity; no subnet scanning or credentials.
        try:
            with socket.create_connection(key, timeout=2):
                result = {'code':'port_open', 'message':'A porta RTSP respondeu. Isso confirma acesso à porta, mas não valida a senha, o caminho do vídeo ou o codec.'}
        except ConnectionRefusedError:
            result = {'code':'refused', 'message':'O endereço recusou a conexão RTSP. Confira se RTSP/NVR está habilitado e se a porta está correta.'}
        except TimeoutError:
            result = {'code':'timeout', 'message':'O endereço salvo não respondeu a tempo. A câmera pode estar desligada, isolada da rede ou com outro IP após o DHCP.'}
        except OSError as error:
            if isinstance(error, PermissionError) or getattr(error, 'winerror', None) == 10013:
                result = {'code':'denied', 'message':'O sistema bloqueou o acesso à rede. Confira as permissões do aplicativo e as regras do firewall.'}
            else:
                result = {'code':'unreachable', 'message':'Não foi possível alcançar o endereço salvo pela rede. Confira a conexão e se o IP da câmera mudou.'}
        if len(CACHE) >= 32:
            CACHE.clear()
        CACHE[key] = (time.monotonic(), result)
        return result
