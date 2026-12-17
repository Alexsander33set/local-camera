#!/bin/sh
# Run only in a disposable container: installs OS packages as root.
set -eu
cd /src
source_dir=/src
offline=
if [ "$#" -ne 0 ]; then
    archive=$1
    (cd -- "$(dirname -- "$archive")" && sha256sum --strict --check "$(basename -- "$archive").sha256")
    release_dir=$(mktemp -d)
    trap 'rm -rf -- "$release_dir"' EXIT
    tar -xzf "$archive" -C "$release_dir"
    source_dir="$release_dir/$(basename -- "$archive" .tar.gz)"
    offline=--offline
fi
if command -v python3 >/dev/null 2>&1; then
    echo 'Expected a minimal image without Python' >&2
    exit 1
fi
if sh "$source_dir/install.sh" --help >/tmp/preflight.log 2>&1; then
    echo 'Missing-Python check failed' >&2
    exit 1
fi
cat /tmp/preflight.log
sh "$source_dir/install.sh" --install-deps --help
command -v ffmpeg
command -v ffprobe
command -v ip
python3 -m unittest discover -s tests -v
python3 tests/smoke-install.py --source "$source_dir" ${offline:+"$offline"}
