#!/bin/sh
# POSIX bootstrap; no Python or Node is needed to reach prerequisite checks.
set -eu
cd -- "$(dirname -- "$0")"
if [ "$(uname -s)" != Linux ]; then
    echo 'Suporte inicial: Linux x86-64 e ARM64.' >&2
    exit 1
fi
case "$(uname -m)" in
    x86_64|aarch64) ;;
    *) echo 'Arquitetura não suportada: requer x86-64 ou ARM64.' >&2; exit 1 ;;
esac
if [ "${1-}" = --install-deps ]; then
    shift
    if ! command -v apt-get >/dev/null 2>&1; then
        echo 'Instalação automática de dependências: Debian/Ubuntu/Zorin com apt-get. Veja README.md para outras distribuições.' >&2
        exit 1
    fi
    if [ "$(id -u)" = 0 ]; then
        apt-get update
        apt-get install -y --no-install-recommends python3 ca-certificates ffmpeg iproute2
    else
        if ! command -v sudo >/dev/null 2>&1; then
            echo 'Peça ao administrador para instalar python3, ca-certificates, ffmpeg e iproute2.' >&2
            exit 1
        fi
        sudo apt-get update
        sudo apt-get install -y --no-install-recommends python3 ca-certificates ffmpeg iproute2
    fi
fi
if ! command -v python3 >/dev/null 2>&1; then
    echo 'Python ausente. Em Debian/Ubuntu/Zorin: sh install.sh --install-deps (demais opções depois).' >&2
    exit 1
fi
python3 - <<'PY'
import sys
if sys.version_info < (3, 10):
    sys.exit('Requer Python >= 3.10. Use Ubuntu >= 22.04, Debian >= 12 ou instale uma versão compatível.')
try:
    import ssl, urllib.request, fcntl
    # OpenSSL can load hashed CA directories lazily; an empty get_ca_certs()
    # result does not mean certificates are absent (minimal Ubuntu 22.04).
    import os
    paths = ssl.get_default_verify_paths()
    if not paths.cafile and not (paths.capath and os.path.isdir(paths.capath) and os.listdir(paths.capath)):
        sys.exit('Certificados CA ausentes. Instale ca-certificates; em sistemas apt use --install-deps.')
except ImportError:
    sys.exit('Instalação Python incompleta: requer ssl, urllib.request e fcntl da biblioteca padrão.')
PY
exec python3 install.py "$@"
