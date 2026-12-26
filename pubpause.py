#!/usr/bin/env python3
"""Publisher-only update after the owner has paused its existing timer."""
import hashlib, os, subprocess, sys, time
from pathlib import Path
EXPECTED = '176c5a8c6e161ebc16a47134a8e6e64201f749c42f0417ed621d10f8684f8197'
SERVICE = 'dawn-lifecycle-publisher.service'
def prepare(path):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != EXPECTED:
        raise RuntimeError('dawn-fix.py checksum mismatch; no change')
    source = raw.decode('utf-8')
    # Exact reviewed publisher run() delta only. No fake systemd observations:
    # inactive/enabled timer is an explicit prerequisite, and stays paused on
    # failure. Resume the same timer only after successful source placement.
    edits = (
        ("    require(system('is-enabled',TIMER)=='enabled' and system('is-active',TIMER)=='active','Publisher timer not active and enabled')",
         "    require(system('is-enabled',TIMER)=='enabled' and system('show',TIMER,'-p','ActiveState','--value')=='inactive','Publisher timer must be paused and enabled')"),
        ("        verify_old();inactive()\n        stop_attempt=True;system('stop',TIMER)\n        inactive();verify_old()",
         "        verify_old();inactive()\n        require(system('show',TIMER,'-p','ActiveState','--value')=='inactive','Publisher timer changed')\n        stop_attempt=True\n        inactive();verify_old()"),
        ("        inactive();verify_old()\n        changed=True;atomic(DROP,unit(DEST/'repair.py'),0o644)",
         "        inactive();verify_old()\n        require(system('show',TIMER,'-p','ActiveState','--value')=='inactive','Publisher timer changed')\n        changed=True;atomic(DROP,unit(DEST/'repair.py'),0o644)"),
        ("            if stop_attempt and safe:\n                if complete:system('reset-failed',SERVICE)",
         "            if stop_attempt and safe and complete:\n                if complete:system('reset-failed',SERVICE)"),
    )
    for before, after in edits:
        if source.count(before) != 1:
            raise RuntimeError('Reviewed publisher source changed; no change')
        source = source.replace(before, after, 1)
    context = {'__name__': 'publisher_only', '__file__': str(path)}
    exec(compile(source, str(path), 'exec'), context)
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
    print('Waiting for normal publisher service to finish; timer must already be paused.', flush=True)
    wait_and_run(run, status, time.sleep)
if __name__ == '__main__':
    try:
        main()
    except RuntimeError as exc:
        print('HOLD:', str(exc), file=sys.stderr)
        sys.exit(1)
