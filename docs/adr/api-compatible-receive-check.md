# ADR: Standalone read-only API/broker compatible receive check

**Status:** Source decision. A successful local receipt is a prerequisite for a separate controller adoption and publication decision, not a deployment.

## Decision

The existing `install-app-route.sh` provides a distinct `api --receive-check` entry. It does not stage or apply the API controller, change the production registry tag, start or stop services, activate a broker or Drone0, or modify any application, route, vault or database state. Its temporary root-private source package is checksum-verified and removed on exit. The ordinary `api --check` remains the older incumbent/precheck, not compatible-receive evidence. `api --apply` and the combined `edge-api-receive` legacy commissioning path remain explicitly held.

The first compatible receipt binds the independently signed Edge source-only commission published by installer #111, not a new running Edge build. The exact prerequisites are its source carrier `sha256:db4762f913a6d2b07066f0042d4dc83f61358a24ff51b5001330c67dfef783da`, immutable config `sha256:1ba3011a659d27959f43cfe45b0e2deac1427fd9222ceef9ccea34b98016ee7e`, archive `375358bd239c4bfe01b055e43f5742319a73ee8f6b8ce2989ab5ade818be3eb7` and canonical installed source manifest `b084aa17ad40d4c2c8e86a10addec4d5765efe2cd7c9987ab88fa2c77e88951f`. The current commissioned source must have ABI 1, with distinct compatible, authenticated active and retained ABI 3 runtime identities. A package cached by Docker or a source installer success message alone is insufficient; the reader authenticates actual installed source bytes, source receipt, high-water mark, and the active and retained pair under the canonical Edge lock. Do not reinstall the same source merely to repeat this read-only check.

## Owner-local sequence

After this exact wrapper has passed ordinary review and been published under a protected signed installer revision, verify its immutable download and SHA-256. Run the exact file locally as the owner:

```sh
sudo bash install-app-route.sh api --receive-check
```

Optional `--verbose` or `--debug` may be supplied individually. These flags are accepted by the standalone check; fixed safe terminal diagnostics are deliberately used in place of raw credentials, traces, vault values or container records. No extra verbosity flag changes its permissions or checks.

The existing API incumbent updater must already be paused under its ordinary service/timer contract. The checker verifies this instead of stopping a timer. It retains the four existing app lock file descriptions and obtains the canonical Edge lock through the signed reader. The exact previously signed API/broker target (044.1, order `[52904520456,1]`) must already be present in the existing local image cache. There is no pull, login, registration, restart or retry loop in this check. If the cache is missing, use only a separately authorized exact normal immutable prefetch mechanism; never substitute a mutable tag or unsigned image.

The checker observes the owner vault custody through its existing read-only contract, not by exposing content. It compares current incumbent state and absence of outstanding adoption intent against repeated source, marker, high-water, target and actual signed pair evidence. All pair observations must agree; only Docker's unordered mount-row presentation is normalized, with the full typed rows and unique destinations preserved. A busy lock, unknown source, expired/foreign retained pair or an unresolved route/intent holds without changing local state.

## Diagnostic and evidence contract

| Output | Meaning |
| --- | --- |
| `API_RECEIVE_CHECK` | Standalone read-only check has started. Not a success claim. |
| `HOLD_EDGE_ABI1_SOURCE_REQUIRED` | The required installed normal-source evidence is absent. Complete the separately signed Edge source path before retrying. |
| `HOLD_TARGET_CACHE_UNPROVED` | Exact signed API/broker target could not be authenticated from local cache. No automatic pull was attempted. |
| `HOLD_API_COMPATIBLE_RECEIVE` | Another exact safety/custody/state/signature/pair prerequisite failed. Preserve the existing state and report the fixed diagnostic. |
| `HOLD_EDGE_API_RECEIVE_NOT_COMMISSIONED` | The combined source/receive path remains unavailable; do not bypass it. |
| `PASS_API_COMPATIBLE_RECEIVE` | Exact read-only source and current pair, target and vault custody were verified. The typed summary contains source archive/manifest and receipt hashes and explicit false activation/publication/adoption/timer flags. |

A successful check does not install an API or broker controller, adopt either slot, commit a production pointer, start a timer, or prove that Drone0 is connected. Treat its receipt as a point-in-time proof to be revalidated during the separately authorized next operation. A failure is not permission to clear locks, disable controls, purge a retained role, alter the source manifest, or advance the registry. Report the safe typed status and exact receipt hashes only; never share private credentials or local vault contents.
