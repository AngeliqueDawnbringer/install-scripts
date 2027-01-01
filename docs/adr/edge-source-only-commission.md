# ADR: Exact signed Edge source-only commissioning

**Status:** Source decision; deployment and compatible API receive remain separate observed outcomes.

## Decision and boundary

The one-time `install-edge-source.py` launcher installs a compatible signed Edge controller/updater source package without rebuilding or replacing the running gateway or ACME role. It is not the regular Edge runtime installer and does not publish or change the production registry tag. It uses the existing root-owned GHCR credential and pinned Ed25519 public key; no new credential, daemon permission, or app-timer changes are required. The exact immutable package is:

- Carrier `sha256:db4762f913a6d2b07066f0042d4dc83f61358a24ff51b5001330c67dfef783da`
- Carrier config `sha256:1ba3011a659d27959f43cfe45b0e2deac1427fd9222ceef9ccea34b98016ee7e`
- Source archive `375358bd239c4bfe01b055e43f5742319a73ee8f6b8ce2989ab5ade818be3eb7`
- Signed source control order `[53071552986,1]`, source ABI 1, compatible runtime ABI 3.

The runtime signed identity remains the existing 037.1 role lineage. A signed source carrier, green CI, or a cached carrier is not evidence that the controller was installed or that API/broker receive succeeded. The existing production and rollback gates remain authoritative, including the signed risk expiration (2027-01-05 01:01:22 UTC for this package). Do not extend that deadline by editing a local pin or clock.

## Operator sequence

Only after the exact launcher is published through the ordinary protected installer pipeline and its immutable source revision and SHA-256 are verified, download that immutable file to the owner's local host. Run the exact file with `sudo python3 -I -B install-edge-source.py --check` first. The check verifies the existing credential/key and signed immutable source and may cache the exact source carrier; it does not install source or activate a runtime. It is not an offline command and cannot succeed if the immutable carrier or required local Docker projection is unavailable. No credential content should be copied into a terminal report.

If the check succeeds, the owner may run the same verified file with `sudo python3 -I -B install-edge-source.py --debug` (or omit the flag for normal mode, or use `--verbose`). Do not combine verbosity flags, substitute a carrier, or change the launcher. This is a one-time owner-local source commissioning action, not an instruction to cut over the runtime or pause other services. Idle/busy existing app locks, existing Edge state, rollback readiness, source integrity, local credential custody and signed expiry must be proved; if a lock is busy, retry only after the actual ongoing legitimate operation is complete. Do not remove locks, disable timers or bypass the child checks.

The launcher retains the existing five app locks through inherited file descriptions while the authenticated child owns the canonical Edge lock and its installation/rollback checks. It rechecks the exact installed source manifest before success. Unknown, contradictory or unsupported Docker metadata holds; the narrowly supported classic local image-config fallback is read-only and requires the exact immutable digest and root-private custody. No alternate file or daemon path is accepted.

## Safe diagnostics and evidence

| Last fixed stage | Meaning (not a success claim) |
| --- | --- |
| `SOURCE_BOOTSTRAP_VERIFY_EXISTING_CONFIG` | Existing root-owned credential and public key validation. |
| `SOURCE_BOOTSTRAP_CACHE_EXACT_IMMUTABLE_CARRIER` | Exact immutable carrier caching/inspect; not a role pull or deployment. |
| `SOURCE_BOOTSTRAP_SIGNED_SOURCE_ONLY_VERIFIED` | Carrier signature, rich source proof, archive closure and pins accepted. |
| `SOURCE_BOOTSTRAP_LEGACY_APP_CUSTODY` | Existing lock custody checked; no timer manipulation. |
| `SOURCE_BOOTSTRAP_INITIAL_SOURCE_COMMISSION` | Authenticated child executing source-only installation under its own gates. |
| `SOURCE_BOOTSTRAP_EXACT_INSTALLED_SOURCE_READBACK` | Exact installed source manifest rechecked; no runtime deployment claim. |

A terminal `HOLD source-only bootstrap` means the operator should retain the last fixed stage and typed child diagnostic, not retry blindly or share private configuration. A successful `CHECK_ONLY` is not installation. If the child holds or fails, preserve the current signed source/runtime/rollback state and its own durable evidence; do not overwrite or delete retained data to force progress. A new approved signed carrier or supported local corrective procedure is needed for actual integrity or expiry failures.

The separate compatible API/broker receiver requires authenticated local source state and distinct active and retained compatible signed runtime identities, with its own local rollback/route checks and ordinary release authority. This ADR does not approve an API pointer, its activation, any registry write, or any replacement of the existing rollback. A successful source-only install is a prerequisite, not a proof of that later receive.
