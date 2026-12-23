#!/usr/bin/env python3
"""Drain service output into bounded logs without persisting raw credentials."""
import os
import json
import re
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading

from session_logs import SessionLogs, classify_error


def main():
    name, *command = sys.argv[1:]
    if name not in ('video', 'controls') or not command:
        raise SystemExit(2)
    os.umask(0o077)
    logs = SessionLogs(Path(__file__).resolve().parent / 'logs')
    run = secrets.token_hex(8)
    try:
        cameras = json.loads((Path(__file__).resolve().parent/'settings.json').read_text(encoding='utf-8')).get('cameras', [])
    except (OSError, ValueError):
        cameras = []
    def record(event, **data):
        try:
            logs.service(name, event, {'run': run, **data})
        except OSError:
            pass  # Diagnostics must not interrupt the stream.
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    def stop(signum, frame):
        if child.poll() is None:
            child.terminate()
            def kill_if_needed():
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    child.kill()
            threading.Thread(target=kill_if_needed, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    if os.name == 'nt' and name == 'video':
        from windows_service import on_stop
        on_stop(name, lambda: stop(None, None))
    record('process_start', process_id=child.pid)
    try:
        while True:
            line = child.stdout.readline(4096)
            if not line:
                break
            text = line.decode('utf-8', 'replace')
            # Record classification only. go2rtc URLs and arbitrary exception text stay out of logs.
            code = classify_error(text)
            if code != 'unknown' or ' ERR ' in text or ' WRN ' in text or 'Traceback' in text:
                camera_id = next((c.get('id', '') for c in cameras if re.search(r'(?<![0-9.])' + re.escape(str(c.get('host', ''))) + ':' + str(c.get('rtsp_port', 554)) + r'(?![0-9])', text)), '')
                stage = 'read' if 'read tcp' in text else 'write' if 'write tcp' in text else 'connect' if 'dial tcp' in text else ''
                record('service_error', code=code, stage=stage, camera_id=camera_id)
        status = child.wait()
        record('process_exit', exit_code=status)
        return status
    finally:
        child.stdout.close()
        if child.poll() is None:
            stop(signal.SIGTERM, None)
            child.wait()


if __name__ == '__main__':
    raise SystemExit(main())
