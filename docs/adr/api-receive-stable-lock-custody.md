# ADR: API receive lock custody and carrier-read diagnostics

Status: proposed for ordinary independent review; this does not enable commission or apply.

## Context and decision

The read-only API receive check retains the canonical application lock open file descriptions while authenticating local source, incumbent and retained rollback images, and the exact Edge pair. A competing installer can open the same lock with truncation before its nonblocking flock fails. A disposable Linux experiment reproduced changes to mtime and ctime with the same device, inode, length and held exclusive lock. The current installer source contains such open-before-flock patterns. This establishes a false-hold mechanism, not the cause of any particular production observation.

Use the stable identity tuple (device, inode, mode, owner, group, link count) only for the canonical lock objects. Retain the original path identity across attempts, independently validate the canonical path and original open file description, and continue checking root ownership, mode 0600, single link and ACL constraints. A canonical inode replacement or unsafe ownership, mode, link or ACL still holds. Do not apply this identity relaxation to source, package, state, marker, receipt or other data files: those retain the existing full identity and byte-exact fences.

Only EAGAIN/EWOULDBLOCK from the actual nonblocking flock may enter the existing bounded linear contention wait. Close all acquired file descriptions before each wait; do not retry an unrelated read, semantic failure or post-acquisition loss of custody. Preserve the existing time budget and fail closed if a canonical identity changes.

The carrier inspection uses the existing controlled Docker read and exact immutable digest. Separate bounded categories distinguish reference, lock-before, Docker-read/output, lock-after, JSON, shape and labels failures. Do not print raw inspection output, credentials or paths and do not silently skip an unknown candidate. The existing unique signed candidate and role/rollback proof remains mandatory; no config-ID fallback or change to the authoritative signature verifier is introduced.

## Verification and operational scope

The ordinary native lane must verify the packed source, actual losing-truncation and replacement cases, active and retained proof composition, and the existing disposable upgrade/rollback fixture. A successful read-only check is evidence for its exact local observation, not permission to apply or proof that a release is installed. No host commands, runtime pointers, application timers, optional enrollment or operational commission flags are changed by this decision. The separate dormant operational candidate requires its own independent review and compatibility assessment before admission.
