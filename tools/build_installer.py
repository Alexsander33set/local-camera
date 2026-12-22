"""Build a versioned Linux installer archive with the pinned go2rtc binary."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from install import ASSETS, go2rtc_binary, read_app_version

PLATFORMS = {'amd64': 'x86_64', 'arm64': 'aarch64'}
INSTALLER_FILES = (
    'VERSION', 'LICENSE', 'README.md', 'docs/guia.md', 'SECURITY.md', 'THIRD_PARTY.md',
    'install.py', 'install.sh', 'config.example.json', 'runtime-files.json',
)


def runtime_bundle():
    for name in json.loads((ROOT/'runtime-files.json').read_text()):
        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Caminho inválido no manifesto de instalação.')
        source = ROOT/'camera_local'/relative
        if not source.is_file() or not source.resolve().is_relative_to(ROOT/'camera_local'):
            raise ValueError(f'Arquivo de instalação inválido: {name}')
        yield 'camera_local/' + relative.as_posix()


def build(arch, output, binary=None):
    version = read_app_version()
    package = f'camera-local-v{version}-linux-{arch}'
    go2rtc = go2rtc_binary(PLATFORMS[arch], binary)
    output.mkdir(parents=True, exist_ok=True)
    archive = output/f'{package}.tar.gz'
    checksum = output/f'{archive.name}.sha256'

    def add(tar, name, content, executable=False):
        entry = tarfile.TarInfo(f'{package}/{name}')
        entry.mode = 0o755 if executable else 0o644
        entry.size = len(content)
        tar.addfile(entry, io.BytesIO(content))

    with archive.open('wb') as stream, gzip.GzipFile(filename='', mode='wb', fileobj=stream, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w') as tar:
            for name in sorted([*INSTALLER_FILES, *runtime_bundle()]):
                add(tar, name, (ROOT/name).read_bytes(), name in ('install.sh', 'camera_local/abrir-camera'))
            add(tar, 'go2rtc', go2rtc, executable=True)
    checksum.write_text(f'{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n')
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arch', required=True, choices=PLATFORMS)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--go2rtc', type=Path, help='Use a local binary verified against the pinned SHA-256.')
    args = parser.parse_args()
    if PLATFORMS[args.arch] not in ASSETS:
        parser.error('A arquitetura está ausente do manifesto do go2rtc.')
    print(build(args.arch, args.output, args.go2rtc))


if __name__ == '__main__':
    main()
