"""File locks and private files for the per-user runtime."""
import os

def lock_file(stream):
    if os.name == 'nt':
        import msvcrt
        msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
    else:
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX)


def open_private(path, flags):
    if os.name != 'nt':
        return os.open(path, flags | os.O_NOFOLLOW, 0o600)
    import stat
    import msvcrt
    import ctypes
    from ctypes import wintypes as wt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    create.restype = wt.HANDLE
    # Share deletion so switching recordings works even during an HTTP download.
    write = flags & os.O_WRONLY
    handle = create(str(path), 0x40000000 if write else 0x80000000, 7, None,
                    4 if flags & os.O_CREAT else 3, 0x00200000, None)  # OPEN_REPARSE_POINT
    if handle == wt.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_BINARY | (flags & (os.O_WRONLY | os.O_APPEND)))
    except OSError:
        kernel.CloseHandle(wt.HANDLE(handle))
        raise
    try:
        info = os.fstat(fd)
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or not stat.S_ISREG(info.st_mode):
            raise OSError('Invalid private file.')
        return fd
    except Exception:
        os.close(fd)
        raise
