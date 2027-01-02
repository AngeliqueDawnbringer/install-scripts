# ADR: Normal API source commissioning and first signed rollout

Status: proposed for independent review and ordinary installer publication. This decision does not report a production deployment.

## Scope

Normal API and broker upgrades are independent of optional worker enrollment commissioning. This first-existing-install path is bound to the exact signed normal target `2027.01.01-057.1`, control order `[53176195260,1]`, immutable release carrier `sha256:862c9e8f9dd2fcf9055f5caa89474d365f8ac19f39d13e37647c7d5e23f310b8`, and signed receipt SHA-256 `7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760`. The bound target revision is `dc5ba3db02c772ac649ffa6eabba26c70f185bc03a21c76ed31e0bc2cc819917`. The production pointer is not changed. The existing read-only receive selectors and legacy/optional apply holds remain unchanged. No optional vault creation, enrollment approval, identity change or worker activation is part of this operation.

A successful `api --receive-check-normal` result is evidence of the exact observed local state and compatibility, not source adoption or activation. The source transaction repeats its own authenticated local checks; an earlier PASS or a screenshot cannot substitute for them. The separately signed normal release, immutable cached role images, actual incumbent and retained rollback, selected Edge route, ordinary legacy mounts and absence of optional enrollment markers must all agree. The API-specific service and timer must already be paused under the existing custody contract; no other application timer is stopped. A clean installation is a separate lifecycle, not this first-existing-install source commissioning transaction.

## Explicit operator action

Only after this reviewed installer is published on protected main, verify the downloaded `install-app-route.sh` against the immutable published commit and its published SHA-256 registry. The exact proposed wrapper for this decision has SHA-256 `be09d4018d4d24d6b7b2a15c231d1e8c4639a5410b15ae2d1662877b38ce7523`. Do not execute a draft or an unverified download.

The explicit owner-local source commissioning command is:

```sh
sudo bash install-app-route.sh api --commission-normal --debug
```

Normal invocation and `--verbose` are also supported. Debug reports bounded stages and categories, not raw credentials or inspection output. A missing canonical lock holds; it is not permission to create or replace locks or retry an unrelated failure. Each of the three pre-mutation acquisitions (initial read-only preflight, post-prefetch read-only reproof, and final source transaction admission) waits only on genuine EAGAIN/EWOULDBLOCK from the actual nonblocking flock, with the established bounded 10-second linear backoff and 300-second budget per acquisition. Failed partial acquisitions release all acquired descriptors before waiting and re-attest canonical identity. Once final source transaction admission succeeds, keep the same four open file descriptions through the body and any necessary late recovery; never retry the body or replay recovery. An unsafe or replaced lock, permission failure, post-acquisition loss of custody or non-contention failure holds.

The command authenticates the exact source package and signed release, uses strictly scoped immutable cache acquisition only if a successful exact digest inventory proves a target absent, and re-proves all local custody before staging. Under the retained locks it preserves the prior source, records durable intent, atomically replaces the controller source, records the committed source and completion witness, and validates the final source and lock identity before clearing intent. A late ambiguous failure remains held. Do not delete the intent, completion witness, or lock files, write placeholder markers, or initiate rollout after a hold. Preserve the prior source and exact local evidence for the supported recovery path.

The expected successful readback is a source-adoption receipt with `source_applied:true`, `activation_authorized:false`, `publication_authorized:false`, and `timer_started:false`. This is source commissioning only; it does not start containers, switch a route, or start a service or timer.

## Normal rollout and rollback

After exact source adoption is confirmed and the normal rollout is authorized, the existing `dawn-production@api.service` is the sole ordinary service entry. It invokes `/usr/bin/python3 -I /var/lib/dawn-rollout/api/roll.py api`. The controller re-verifies current source, exact completion witness, boot, retained locks and signed release evidence before its normal inactive-slot transaction. It retains the healthy selected incumbent as rollback, verifies the owned replacement role set and ordinary mounts, and uses the existing typed Edge handoff and recovery path. It must not be run after an unresolved source intent, foreign source/marker, or failed custody check.

Confirm actual signed API and broker selection and the retained rollback before restoring the existing `dawn-production@api.timer`. The installer does not start that timer. The fixed first target is not a dynamic future release resolver, and successful source commissioning on one boot does not attest a later boot. Future target selection and boot reattestation require their own verified admission; the existing fixed controller never treats a different target or stale receipt as authorized.

The normal source and disposable role lifecycle fixtures exercise package custody, actual lock semantics, source transaction and rollback holds. These are not a production health receipt. Record actual deployment only after observing live selected roles and the retained rollback.
