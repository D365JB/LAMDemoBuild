"""Cross-process named lock for parallel gap builders editing shared artefacts (form XML, shared web resources, CSVs).

    from gaplock import lock
    with lock("form-opportunity"):
        ...

CLI: python provision/gaplock.py <name> -- <command...>   (runs the command while holding the lock)
Locks older than 15 minutes are treated as stale and taken over.
"""
import os
import subprocess
import sys
import time
from contextlib import contextmanager

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".locks")
STALE = 15 * 60


@contextmanager
def lock(name, wait=1800):
    os.makedirs(DIR, exist_ok=True)
    path = os.path.join(DIR, name.replace("/", "_").replace("\\", "_") + ".lock")
    start = time.time()
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.time()}".encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(path) > STALE:
                    os.remove(path)
                    continue
            except OSError:
                pass
            if time.time() - start > wait:
                raise TimeoutError(f"lock {name} busy")
            time.sleep(3)
    try:
        yield
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


if __name__ == "__main__":
    i = sys.argv.index("--")
    with lock(sys.argv[1]):
        sys.exit(subprocess.call(sys.argv[i + 1:]))
