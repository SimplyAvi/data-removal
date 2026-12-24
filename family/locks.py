"""Locks on open files, the same on macOS, Linux and Windows.

macOS and Linux lock with flock, as the family layer always has. Windows has no fcntl module, so there the first byte
of the file is locked with LockFileEx, which gives what the family layer needs of flock: shared and exclusive locks, a
wait or an immediate refusal, and a lock that belongs to one open file, so a second open of the same file is refused
it, in this process or another. On every system the lock goes when its file is closed or its process ends.

A lock that cannot be had at once, when the caller asked not to wait, raises BlockingIOError, as flock does.
"""

import os

if os.name == 'nt':
    import ctypes
    import errno
    import msvcrt
    from ctypes import wintypes

    _LOCKFILE_FAIL_IMMEDIATELY = 0x1
    _LOCKFILE_EXCLUSIVE_LOCK = 0x2
    _ERROR_LOCK_VIOLATION = 33

    class _Overlapped(ctypes.Structure):
        # Where the locked range starts. Its first two fields are pointer-sized, so it has OVERLAPPED's layout on 32-
        # and 64-bit Windows.
        _fields_ = [('Internal', ctypes.c_void_p), ('InternalHigh', ctypes.c_void_p), ('Offset', wintypes.DWORD),
                    ('OffsetHigh', wintypes.DWORD), ('hEvent', wintypes.HANDLE)]

    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _LockFileEx = _kernel32.LockFileEx
    _LockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                            ctypes.POINTER(_Overlapped)]
    _LockFileEx.restype = wintypes.BOOL
    _UnlockFileEx = _kernel32.UnlockFileEx
    _UnlockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                              ctypes.POINTER(_Overlapped)]
    _UnlockFileEx.restype = wintypes.BOOL

    def _lock(handle, exclusive, wait):
        flags = (_LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0) | (0 if wait else _LOCKFILE_FAIL_IMMEDIATELY)
        if not _LockFileEx(msvcrt.get_osfhandle(handle.fileno()), flags, 0, 1, 0, ctypes.byref(_Overlapped())):
            code = ctypes.get_last_error()
            if code == _ERROR_LOCK_VIOLATION:
                raise BlockingIOError(errno.EWOULDBLOCK, 'Another open file holds this lock.')
            raise ctypes.WinError(code)

    def unlock(handle):
        if not _UnlockFileEx(msvcrt.get_osfhandle(handle.fileno()), 0, 1, 0, ctypes.byref(_Overlapped())):
            raise ctypes.WinError(ctypes.get_last_error())
else:
    import fcntl

    def _lock(handle, exclusive, wait):
        fcntl.flock(handle, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | (0 if wait else fcntl.LOCK_NB))

    def unlock(handle):
        fcntl.flock(handle, fcntl.LOCK_UN)


def shared(handle, wait=True):
    _lock(handle, False, wait)


def exclusive(handle, wait=True):
    _lock(handle, True, wait)
