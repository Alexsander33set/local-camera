"""Signal only services belonging to this installation and desktop session."""
import ctypes
from ctypes import wintypes as wt
import hashlib
from pathlib import Path
import threading

kernel = ctypes.WinDLL('kernel32', use_last_error=True)
kernel.CreateEventW.argtypes = [wt.LPVOID, wt.BOOL, wt.BOOL, wt.LPCWSTR]
kernel.CreateEventW.restype = wt.HANDLE
kernel.OpenEventW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
kernel.OpenEventW.restype = wt.HANDLE
kernel.SetEvent.argtypes = kernel.CloseHandle.argtypes = [wt.HANDLE]
kernel.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
prefix = 'Local\\CameraLocal-' + hashlib.sha256(str(Path(__file__).resolve().parent).lower().encode()).hexdigest()


def running(name, stop=False):
    handle = kernel.OpenEventW(2, False, prefix + name)
    if not handle:
        if ctypes.get_last_error() != 2:
            raise ctypes.WinError(ctypes.get_last_error())
        return False
    try:
        if stop and not kernel.SetEvent(handle):
            raise ctypes.WinError(ctypes.get_last_error())
        return True
    finally:
        kernel.CloseHandle(handle)


def on_stop(name, callback):
    # Keep the event alive until process exit, including during cleanup.
    handle = kernel.CreateEventW(None, True, False, prefix + name)
    if not handle or ctypes.get_last_error() == 183:
        raise OSError('Serviço já iniciado ou indisponível.')
    def wait():
        if kernel.WaitForSingleObject(handle, 0xffffffff) == 0:
            callback()
    threading.Thread(target=wait, daemon=True).start()
