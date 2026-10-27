"""Local-volume validation and a process-lifetime advisory owner lock."""
import os
from pathlib import Path
import re

from storage.errors import StorageError, translate_error


def _windows_drive_type(path: Path) -> int:
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    get_volume = kernel.GetVolumePathNameW
    get_volume.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    get_volume.restype = wintypes.BOOL
    drive_type = kernel.GetDriveTypeW
    drive_type.argtypes = [wintypes.LPCWSTR]
    drive_type.restype = wintypes.UINT
    volume = ctypes.create_unicode_buffer(32768)
    if not get_volume(str(path), volume, len(volume)):
        raise StorageError('DB_PATH_NOT_LOCAL')
    return drive_type(volume.value)


def _network_mount(path: Path) -> bool:
    # Linux supports CI/development; the product's volume policy is Windows-first.
    mounts = Path('/proc/self/mountinfo')
    if not mounts.exists():
        return False
    matches = []
    for line in mounts.read_text(encoding='utf-8').splitlines():
        before, after = line.split(' - ', 1)
        mount = re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), before.split()[4])
        point = Path(mount)
        if path == point or point in path.parents:
            matches.append((len(point.parts), after.split()[0]))
    kind = max(matches, default=(0, ''))[1]
    return kind in {'nfs', 'nfs4', 'cifs', 'smb3', '9p', 'fuse.sshfs', 'afpfs', 'davfs'}


def local_directory(value: str | Path) -> Path:
    text = str(value)
    if text.startswith(('\\\\', '//', 'file:')) or '\x00' in text:
        raise StorageError('DB_PATH_NOT_LOCAL')
    path = Path(value)
    if not path.is_absolute():
        raise StorageError('DB_PATH_NOT_LOCAL')
    try:
        path = path.resolve()
        if str(path).startswith(('\\\\', '//')):
            raise StorageError('DB_PATH_NOT_LOCAL')
        ancestor = path
        while not ancestor.exists():
            ancestor = ancestor.parent
        if not ancestor.is_dir():
            raise StorageError('DB_PATH_NOT_LOCAL')
        if os.name == 'nt':
            if _windows_drive_type(ancestor) != 3:  # DRIVE_FIXED, not REMOTE/REMOVABLE
                raise StorageError('DB_PATH_NOT_LOCAL')
        elif _network_mount(path):
            raise StorageError('DB_PATH_NOT_LOCAL')
        return path
    except OSError as error:
        raise translate_error(error) from None


def ensure_single_file(path: Path):
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise StorageError('DB_PATH_NOT_LOCAL')


class OwnerLock:
    """Keep the sidecar inode: unlinking it would permit competing lock owners."""
    def __init__(self, path: Path):
        self.path = path
        self._file = None

    def acquire(self):
        ensure_single_file(self.path)
        try:
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            self._file = os.fdopen(fd, 'r+b', buffering=0)
            if os.fstat(fd).st_nlink != 1:
                raise StorageError('DB_PATH_NOT_LOCAL')
            if os.fstat(fd).st_size == 0:
                self._file.write(b'\0')
            self._file.seek(0)
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise StorageError('DB_IN_USE') from None
        except BaseException:
            self.release()
            raise

    def release(self):
        if self._file is not None:
            # Closing the descriptor releases its OS lock, also after a crash.
            self._file.close()
            self._file = None
