"""Install only the reviewed mail worker update script. Run with python3 -I."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

APP = Path('/opt/dawn-worker')
LOCK = Path('/run/dawn-worker-install.lock')
PENDING = (Path('/var/lib/dawn-manager/pending'), Path('/opt/dawn-patch/worker.pending'))
ORIGINAL = '272d840a36c7f0e4b9b992e475e3a30688c6daf6744f2427f869983aa5f317ff'
REVIEWED = '129f297af7c4a9a10076ab0e99c3af9f7b6e84140fe191941ce3e7de1d382cb1'
LIMIT = 32768


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def trusted(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(kind(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o022,
            'Unsafe path or ownership: ' + str(path))
    if not directory:
        require(info.st_nlink == 1 and 0 < info.st_size <= LIMIT, 'Unexpected file: ' + str(path))
    return info


def file_identity(info):
    # Reading update.sh may advance atime. Retain all other stat checks
    # with nanosecond precision for modification and metadata changes.
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_uid,
            info.st_gid, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def atomic(path, data, mode):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.worker-refresh-')
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fchmod(out.fileno(), mode)
            os.fsync(out.fileno())
        os.replace(tmp, path)
        folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
    finally:
        Path(tmp).unlink(missing_ok=True)


def validate(data, expected):
    require(digest(data) == expected, 'Unexpected update.sh checksum')
    require(data.count(b'refs/heads/main') == 2, 'Incompatible with worker staging wrapper')
    subprocess.run(['/bin/bash', '-n'], input=data, check=True, timeout=5,
                   env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})


def no_pending():
    for path in (*PENDING, APP/'.refresh-base'):
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        raise RuntimeError('Maintenance or recovery pending: ' + str(path))


def refresh(action, candidate=None):
    require(action in ('check', 'install', 'rollback'), 'Invalid action')
    if action != 'rollback':
        validate(candidate, REVIEWED)
    require(APP.resolve(strict=True) == APP, 'Unexpected worker directory')
    trusted(APP.parent, True)
    trusted(APP, True)
    trusted(APP/'worker', True)
    trusted(APP/'worker'/'compose.yaml')
    live = APP/'update.sh'
    backup = APP/'update.sh.before-source-refresh'
    with os.fdopen(os.open(LOCK, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), 'r+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        no_pending()
        info = trusted(live)
        require(stat.S_IMODE(info.st_mode) == 0o755, 'Unexpected updater permissions')
        current = live.read_bytes()
        actual = digest(current)
        require(actual in (ORIGINAL, REVIEWED), 'Unrecognized worker updater SHA-256: ' + actual)
        try:
            trusted(backup)
        except FileNotFoundError:
            require(actual == ORIGINAL, 'Original worker updater backup missing')
            saved = None
        else:
            saved = backup.read_bytes()
            validate(saved, ORIGINAL)
        if action == 'check':
            return 'Installed' if actual == REVIEWED else 'Ready to install'
        if action == 'rollback':
            require(actual == REVIEWED, 'No reviewed update to roll back')
            candidate = saved
        elif actual == REVIEWED:
            return 'Already installed'
        elif saved is None:
            validate(current, ORIGINAL)
            atomic(backup, current, 0o600)
        no_pending()
        expected = file_identity(info)
        require(file_identity(trusted(live)) == expected and live.read_bytes() == current
                and file_identity(trusted(live)) == expected, 'Updater changed during refresh')
        require(trusted(backup) and digest(backup.read_bytes()) == ORIGINAL, 'Backup verification failed')
        atomic(live, candidate, 0o755)
        require(trusted(live) and live.read_bytes() == candidate, 'Verify worker updater before next poll')
        return 'Restored original' if action == 'rollback' else 'Installed'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'install', 'rollback'])
    action = parser.parse_args().action
    if os.geteuid() != 0:
        parser.error('Root required on the mail worker')
    os.umask(0o077)
    try:
        result = refresh(action, None if action == 'rollback' else sys.stdin.buffer.read(LIMIT + 1))
        print(result, '- worker updater only. Timers and containers unchanged.')
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit('Worker refresh held: ' + str(error))
