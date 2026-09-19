#!/bin/sh
# Run only in a disposable container: installs OS packages as root.
set -eu
cd /src
if command -v python3 >/dev/null 2>&1; then
    echo 'Expected a minimal image without Python' >&2
    exit 1
fi
if sh install.sh --help >/tmp/preflight.log 2>&1; then
    echo 'Missing-Python check failed' >&2
    exit 1
fi
cat /tmp/preflight.log
sh install.sh --install-deps --help
python3 -m unittest discover -s tests -v
python3 tests/smoke-install.py
