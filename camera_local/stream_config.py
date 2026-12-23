"""Generate only explicit RTSP sources and loopback listeners."""
import json
import urllib.parse
from pathlib import Path
import tempfile
from catalog import normalize

def build_go2rtc(config, destination):
    config = normalize(config)
    quote = urllib.parse.quote
    def stream(camera, path):
        # Encoding credentials is essential for passwords containing #, @, : etc.
        return f"rtsp://{quote(camera['username'], safe='')}:{quote(camera['password'], safe='')}@{camera['host']}:{camera['rtsp_port']}{path}"
    return '\n'.join([
        'app:', '  modules: [api, ws, rtsp, mp4, webrtc]',
        'api:', f'  listen: "127.0.0.1:{config["video_port"]}"',
        '  static_dir: ' + json.dumps(str(destination / 'web')),
        '  allow_paths: ["/", "/api/streams", "/api/ws", "/api/stream.mp4"]',
        'rtsp:', '  listen: ""',  # No second RTSP listener is needed for browser playback.
        'webrtc:', f'  listen: "127.0.0.1:{config["webrtc_port"]}"',
        f'  candidates: ["127.0.0.1:{config["webrtc_port"]}"]', '  ice_servers: []',
        'streams: {}' if not config['cameras'] else 'streams:',
        *[f'  {camera["id"]}{suffix}: ' + json.dumps(stream(camera, camera[path]))
          for camera in config['cameras'] for suffix, path in (('', 'main_path'), ('_leve', 'sub_path'))], '',
    ])


def write_go2rtc(config, destination):
    """Derive video configuration from the authoritative private JSON at startup."""
    import os
    destination = Path(destination)
    fd, temporary = tempfile.mkstemp(prefix='.streams-', dir=destination)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(build_go2rtc(config, destination))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination/'go2rtc.yaml')
    finally:
        Path(temporary).unlink(missing_ok=True)


def render_windows_assets(config, base):
    # Windows packages are built before the user's loopback ports are known.
    for name in ('app.js', 'web/player.js', 'web/index.html'):
        template = (base/'templates'/name).read_text(encoding='utf-8')
        data = template.replace('__PANEL_ORIGIN__', f"http://127.0.0.1:{config['panel_port']}").replace(
            '__VIDEO_ORIGIN__', f"http://127.0.0.1:{config['video_port']}").encode()
        target = base/name
        if not target.exists() or target.read_bytes() != data:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
                temporary.write(data)
            try:
                Path(temporary.name).replace(target)
            finally:
                Path(temporary.name).unlink(missing_ok=True)
