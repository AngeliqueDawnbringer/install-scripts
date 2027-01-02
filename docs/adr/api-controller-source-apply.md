# ADR: Separate held API controller source-only apply

**Status:** Source decision. Both apply gates remain disabled. This document does not authorize an owner-local apply, a timer, a registry pointer, or a production rollout.

## Decision and separation

The existing protected standalone `api --receive-check` package and its signed API 044.1 target are unchanged. A future source-only apply uses a distinct checksum-closed package overlay: the 32 original files are verified first, the reviewed alternative adopter and controller entrypoint are selected, the pinned read-only receive guard is added, and all 33 final files are checked. The standalone receive package never depends on a future apply flag. The combined legacy `edge-api-receive` path remains disabled. No implicit API apply is accepted.

An owner-local compatible receive receipt is a point-in-time proof, not authorization. Any separately approved later explicit apply must repeat source, signed active and retained Edge V3 identities, cached exact signed API/broker target, paused incumbent and vault custody under the same retained four app lock file descriptions. No additional image pull is performed by this source apply path. The exact existing source and package are checked before staging. Source staging and the durable commit keep the same app locks; the independently authenticated reader obtains the canonical Edge lock without recursively acquiring app locks.

The first exact target remains signed API 044.1 (order `[52904520456,1]`). A newer immutable package does not become the next target until its signed release, role/config/manifest projection, current scope and monotonic order are reviewed and the relevant compatibility and normal pointer decisions are separately proved. No selection by arbitrary mutable tag or blind promotion.

## Durable transaction and failure handling

The source-only adopter retains the existing paused incumbent, backs up exact known source and metadata-only approval, and writes the durable intent before replacing the known controller source. The v2 commit records the source manifest, source marker and high-water evidence hashes, the exact canonical active/retained pair hash and fresh-compatible-proof hash, in addition to prior source, package, approval, initial state and receipt identities. It repeats source, pair, target and custody proofs before and after the source replacement and before and after final intent/commit readback. A later source or pair change invalidates this exact transaction; it is not repaired by editing a receipt.

A proven failure restores only exact known old source under the same locks. Unknown state or a late custody failure remains held with durable intent, or revokes only its own exact commit marker if the intent cannot be restored. Do not remove locks, delete intent or overwrite retained source to make the check pass. A completed source commit still does not start the timer, advance an API production pointer, activate either slot, authorize broker or Drone0 activation, or replace the separate rollout and rollback controller.

## Operator boundary

Use the already protected standalone read-only check as documented in [API compatible receive check](api-compatible-receive-check.md). `api --apply` in this held package must report `HOLD_API_CONTROLLER_SOURCE_APPLY_NOT_COMMISSIONED`. The ordinary API precheck remains distinct from compatible receive. Do not follow an apply command from this ADR or bypass its fixed gate; a future exact, independently reviewed and separately approved protected package must explicitly enable that action. Report only fixed safe status and receipt hashes, not local vault content, credentials, or raw command traces.

Ordinary CI uses disposable package extraction and fixture callbacks, including bytecode-free exact file closure and interrupted transaction tests. Those tests are source evidence, not actual installed source custody or production runtime evidence. Verify owner-local post-application state separately before considering normal runtime release activation.
