# Refresh the mail worker source updater

This is a one-time change to the worker host only. It replaces
`/opt/dawn-worker/update.sh` and keeps the original beside it. The next
normal update with changed sources uses the running runtime as its base.
The existing development wrapper still selects staging until its original
deadline. The independent patcher, signed manager, weekly maintenance,
service units and timers are unchanged. A future signed management release
can supersede this script. Verify its digest again after such a release.

Use a trusted checkout of a green installer revision. Verify its commit and
checksum list independently. Obtain `worker/update.sh` from the reviewed
dawnbringer-api revision
`a15dca75b88b528da5172d7b21ae1cb73ae40acc4730d5066cca049bce3080ba`
using your existing read access. Its workflow tested a disposable image
with a marker in the base runtime. Copy only that script to a private
directory as `candidate.sh`. Do not execute it. The installer reads it on
standard input and checks its SHA-256 before any replacement.

Run in the verified installer directory on the mail worker. Set CANDIDATE
to the absolute path of the copy. Use a quiet interval between updates.
Stop if the monitor reports a pending operation, failed update, insufficient
space, stale broker heartbeat, missing rollback inventory or unexpected
revision. Check for an active worker update even when the file lock is free,
since a process can read a script just before locking.

```bash
(
  set -eu
  sha256sum --strict -c SHA256SUMS
  printf '%s  %s\n' 129f297af7c4a9a10076ab0e99c3af9f7b6e84140fe191941ce3e7de1d382cb1 "${CANDIDATE:?set CANDIDATE}" | sha256sum --strict -c -
  sudo /usr/bin/python3 -I monitor.py
  sudo systemctl show dawn-worker-update.service -p ActiveState -p Result
  sudo /usr/bin/python3 -I worker_refresh.py check < "$CANDIDATE"
)
```

Expect an inactive, successful service and either “Ready to install” or
“Installed”. Only the original 272d840a…17ff or the reviewed replacement
with its verified backup is accepted. Hold on any other digest. Do not edit
the allowlist or remove a maintenance marker. After reviewing those results,
use the same verified files and working directory.

```bash
(
  set -eu
  sudo /usr/bin/python3 -I worker_refresh.py install < "$CANDIDATE"
  sudo /usr/bin/python3 -I worker_refresh.py check < "$CANDIDATE"
  sudo sha256sum /opt/dawn-worker/update.sh /opt/dawn-worker/update.sh.before-source-refresh
)
```

Expect the full candidate hash above and backup
`272d840a36c7f0e4b9b992e475e3a30688c6daf6744f2427f869983aa5f317ff`.
After the next regular poll, inspect the service result and run the verified
monitor again. Check the recorded revision, running source comparison,
worker heartbeat, patch timer and previous image. A no-change poll cannot
prove a new image ran. Allow a normal authorized source change to exercise
the image path. No timer restart or test job is needed.

## Script rollback

Hold source promotions first. With the same quiet interval and a healthy,
unchanged backup, run `sudo /usr/bin/python3 -I worker_refresh.py rollback`
and check the live file against the original digest. This restores the
updater only. The older script may rebuild from a different base on its
next source change. Keep promotions held until runtime compatibility is
reviewed. Container rollback uses the existing image recovery process.
Do not reset timers, replay management releases or remove recovery files.
