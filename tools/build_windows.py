"""Cross-build the per-user Windows x64 setup on Ubuntu with NSIS and zstd."""
import hashlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from build_installer import ROOT, INSTALLER_FILES, read_app_version
from install import empty, stage_runtime

ASSETS = {
    'python.zip': ('https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip',
                   '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'),
    'go.zip': ('https://github.com/AlexxIT/go2rtc/releases/download/v1.9.14/go2rtc_win64.zip',
               'dd4167d75cb04abe618855b7c71f8658bd009f60c1a71835d134d2c11c939907'),
    'ffmpeg.zip': ('https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip',
                   'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'),
    'amr.zst': ('https://repo.msys2.org/mingw/mingw64/mingw-w64-x86_64-opencore-amr-0.1.6-1-any.pkg.tar.zst',
                '39cec71d74f94d63cca90f22e6810818248c15fb2a6bf1ee544dde4cd6e2d1a4'),
}


def build(destination, cache):
    version = read_app_version()
    destination.mkdir(exist_ok=True, parents=True)
    output = destination.resolve()/f'CameraLocal-{version}-Setup-x64.exe'
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        stage = base/'app'
        stage.mkdir()
        for name, (url, digest) in ASSETS.items():
            source = cache/name if cache else base/name
            if not cache:
                urllib.request.urlretrieve(url, source)
            if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
                raise ValueError('Checksum mismatch: ' + name)
        assets = cache or base
        stage_runtime(stage, empty(), windows=True)
        for name in INSTALLER_FILES:
            if name.startswith('install') or name.endswith('.json'):
                continue
            (stage/name).parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT/name, stage/name)
        with zipfile.ZipFile(assets/'python.zip') as archive:
            archive.extractall(stage)
        with zipfile.ZipFile(assets/'go.zip') as archive:
            archive.extract('go2rtc.exe', stage)
        media = stage/'media-tools'
        media.mkdir()
        with zipfile.ZipFile(assets/'ffmpeg.zip') as archive:
            for name in ['bin/ffmpeg.exe', 'bin/ffprobe.exe', 'LICENSE', 'README.txt']:
                with archive.open('ffmpeg-9.1-essentials_build/' + name) as src, (media/Path(name).name).open('wb') as dst:
                    shutil.copyfileobj(src, dst)
        dll = 'libopencore-amrnb-0.dll'
        (stage/dll).write_bytes(subprocess.check_output(['tar', '-xOf', assets/'amr.zst', 'mingw64/bin/' + dll]))
        shutil.copyfile('/usr/share/common-licenses/Apache-2.0', stage/'LICENSE-opencore-amr.txt')
        uninstall = base/'uninstall.nsh'
        with uninstall.open('w') as script:
            for item in sorted(stage.rglob('*'), reverse=True):
                action = 'RMDir' if item.is_dir() else 'Delete'
                name = str(item.relative_to(stage)).replace('/', '\\')
                script.write(f'{action} "$INSTDIR\\app\\{name}"\n')
        subprocess.run(['makensis', f'-DUNINSTALL={uninstall}', '-V2', f'-DVERSION={version}', f'-DOUT={output}',
                        f'-DSTAGE={stage}', ROOT/'tools/windows.nsi'], check=True)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix('.exe.sha256').write_text(f'{digest}  {output.name}\n')


if __name__ == '__main__':
    build(Path('dist'), Path(sys.argv[1]) if len(sys.argv) > 1 else None)
