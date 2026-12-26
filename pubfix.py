#!/usr/bin/env python3
"""One-shot publisher-only retry of the exact reviewed dawn-fix.py."""
import hashlib, os, subprocess, sys, time
from pathlib import Path
EXPECTED = '176c5a8c6e161ebc16a47134a8e6e64201f749c42f0417ed621d10f8684f8197'
SERVICE = 'dawn-lifecycle-publisher.service'
def prepare(path):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != EXPECTED:
        raise RuntimeError('dawn-fix.py checksum mismatch; no change')
    context = {'__name__': 'publisher_only', '__file__': str(path)}
    exec(compile(raw, str(path), 'exec'), context)
    return context['run']
def wait_and_run(run, status, sleep, attempts=180):
    for _ in range(attempts):
        if status() in ('inactive', 'failed'):
            run()
            return
        sleep(1)
    raise RuntimeError('Publisher still busy; no change')
def status():
    p = subprocess.run(['systemctl', 'is-active', SERVICE], capture_output=True, text=True, timeout=5)
    return p.stdout.strip()
def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run as root using sudo')
    os.umask(0o077)
    path = Path(__file__).resolve().with_name('dawn-fix.py')
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin', HOME='/root', LANG='C.UTF-8')
    run = prepare(path)
    print('Waiting for current publisher attempt to finish (up to 3 minutes).', flush=True)
    wait_and_run(run, status, time.sleep)
if __name__ == '__main__':
    try:
        main()
    except RuntimeError as exc:
        print('HOLD:', str(exc), file=sys.stderr)
        sys.exit(1)
