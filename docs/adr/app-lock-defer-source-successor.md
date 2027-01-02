# Existing Web and family controller source successor
Status: source-only operator contract; production use requires the reviewed,
signed protected installer and actual local evidence.

## Scope
The separate `install-app-lock-defer.sh` updates controller source for exactly
one of `web`, `jeanie`, or `tino`. It does not update a serving release,
change a route, stop a role, start a service, enable a timer, or change another
application's locks. It is not a clean-install or first-route commissioner.
The existing `install-app-route.sh` and API source packages remain unchanged.

This revision retains the existing shared ABI1 lock contract. Genuine local
nonblocking writer contention is identified only after canonical lock identity
readback, and all acquired locks are released before a deferred outcome. An
ordinary timer can retry at its next existing interval. Other identity,
signature, permission, and recovery failures stay held. An explicit manual
operation reports a nonzero busy hold, not a successful installation.

## Operator use
Obtain the reviewed installer from the signed protected revision and verify
its SHA-256 against that revision's checksum registry. This exact source
installer is 175242 bytes with SHA-256
`3b48909eff3ed8038379b2a4a7cd5fab12a170197fc82d4accacc1ca79eb55e3`.
Use the already established one-role pause procedure; the helper independently
checks the matching timer/service and old source before modifying anything.
Do not stop unrelated timers or bypass the pause/readback checks.

Run one command for the intended role:

```sh
sudo bash install-app-lock-defer.sh web --debug
```

Substitute `jeanie` or `tino` only when that controller is the intended target.
The optional `--verbose` and `--debug` select deeper safe progress; unknown
arguments are rejected. Default progress reports fixed stages and never raw
credentials, command output, or private state.

The exact predecessor is Web fccc40a9 (with its historical committed source
marker), or family a525fc53. The initial local Edge source must be the
authenticated #62 source map dd1091f5, with every member matching the signed
source archive. A different predecessor or Edge source generation is not
silently adopted; it requires a separately reviewed compatible successor or
first-install path.

## Recovery and completion
The installer proves the current selected signed slot, any retained slot,
unchanged route, and unchanged application state before and after the
source transaction. It retains the old exact source, writes a durable
source intent before replacement, and commits the exact new source marker.
If interrupted, reapplying the same signed source installer can reconcile
only that exact durable intent under the same retained locks. Unknown or
foreign source/state is held, never cleared by deleting a marker.

`SOURCE_ADOPTED` or `SOURCE_ALREADY_CURRENT` confirms only the new local
controller source and marker. The timer remains paused. After an independent
local completion check, use the ordinary existing timer procedure for that
one role. A later serving-build readback is separate deployment evidence.

This change does not implement full route-ABI2 decoupling, automatic
re-evaluation of every historical hold, or partial inactive role/volume
repair. Those independent source contracts and native evidence are required
before broader activation. The existing manual holds and rollback evidence
are not overridden.
