# ADR: Exact signed Edge source-only commissioning

**Status:** Source decision; deployment and compatible API receive remain separate observed outcomes.

## Decision and boundary

The one-time `install-edge-source.py` launcher installs a compatible signed Edge controller/updater source package without rebuilding or replacing the running gateway or ACME role. It is not the regular Edge runtime installer and does not publish or change the production registry tag. It uses the existing root-owned GHCR credential and pinned Ed25519 public key; no new credential, daemon permission, or app-timer changes are required. The exact immutable package is:

- Carrier `sha256:8a5ef8e0b3d25b9455c598596195a390d2b66c54247109f58107fcecb1ca7ecd`
- Carrier config `sha256:529617e5c5511c687f8661fc5717a6de7d08c5c642feab08f4f506e741e55c8a`
- Source archive `329ac1dba15df9b516c587b086732433a4ab080c4bdb678b10fc5b57842307b6`
- Signed source control order `[53149706378,1]`, source ABI 1, compatible runtime ABI 3.

The runtime signed identity remains the existing 037.1 role lineage. A signed source carrier, green CI, or a cached carrier is not evidence that the controller was installed or that API/broker receive succeeded. The existing production and rollback gates remain authoritative, including the signed risk expiration (2027-01-05 01:01:22 UTC for this package). Do not extend that deadline by editing a local pin or clock.

## Operator sequence

Only after the exact launcher is published through the ordinary protected installer pipeline and its immutable source revision and SHA-256 are verified, download that immutable file to the owner's local host. Run the exact file with `sudo python3 -I -B install-edge-source.py --check` first. The check verifies the existing credential/key and signed immutable source and may cache the exact source carrier; it does not install source or activate a runtime. It is not an offline command and cannot succeed if the immutable carrier or required local Docker projection is unavailable. No credential content should be copied into a terminal report.

If the check succeeds, the owner may run the same verified file with `sudo python3 -I -B install-edge-source.py --debug` (or omit the flag for normal mode, or use `--verbose`). Do not combine verbosity flags, substitute a carrier, or change the launcher. This is a one-time owner-local source commissioning action, not an instruction to cut over the runtime or pause other services. Idle/busy existing app locks, existing Edge state, rollback readiness, source integrity, local credential custody and signed expiry must be proved; if a lock is busy, the launcher retries only genuine kernel lock contention after 2, 4 and 8 seconds, releasing all acquired app file descriptions before each wait. Other custody failures hold immediately; custody is never bypassed or retried after the authenticated child begins. Do not remove locks, disable timers or bypass the child checks.

The launcher retains the existing five app locks through inherited file descriptions while the authenticated child owns the canonical Edge lock and its installation/rollback checks. It rechecks the exact installed source manifest before success. Unknown, contradictory or unsupported Docker metadata holds; the narrowly supported classic local image-config fallback is read-only and requires the exact immutable digest and root-private custody. No alternate file or daemon path is accepted.

The previous #61 child held before mutation due to a missing diagnostic argument; the #62 signed source corrects that defect. Expected installed canonical source manifest SHA-256: `dd1091f5aa37da2d75746cba9d79e5fe659d8793dea293e5932f9bf2fdc164b3`.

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

## Reviewed release and launcher evidence (1 January 2027)

The independently verified source-only Edge #62 release has control revision `e46e702b6f639bbfd76948d69927f213cb2311eb74579620d79c8ca7d27a51a7` and protected run 53149706378, attempt 1. Its signed carrier has the exact identities listed above; the immutable readback reports source-only, roles not rebuilt or rescanned, and live runtime not verified. The launcher had 17 source tests pass with normal and optimized Python; ordinary installer candidate run 53150761184 passed all seven jobs (checks, five runtime fixtures and private review). This is source and candidate test evidence, not an installed outcome.

For this operation, stop at **2027-01-01 16:50:57 UTC (17:50:57 Stockholm)**, the conservative previously used evidence deadline. The later signed risk expiry does not extend local approval. If this deadline has passed, stop and obtain fresh approval, even when the carrier still verifies.

The executable SHA-256 of the reviewed launcher is `5e4f5a124d79361440b61f5a104acf618c988ce92fa190fcee7977e088b5d403`. The operator must first receive the immutable, normally published installer revision from the protected pipeline, not a mutable branch or the unmerged candidate. Download its `install-edge-source.py` into the home directory, then run these commands individually, proceeding only after each succeeds:

```sh
cd "$HOME" && printf '%s  %s\n' 5e4f5a124d79361440b61f5a104acf618c988ce92fa190fcee7977e088b5d403 install-edge-source.py | sha256sum -c -
sudo python3 -I -B "$HOME/install-edge-source.py" --check
sudo python3 -I -B "$HOME/install-edge-source.py" --debug
```

The check-only result is not installed source. After the last command, record its fixed terminal source-readback stage and result; do not infer success from the earlier carrier verification. Do not replay old installer #111 or the failed historical #61 child. Stop on any HOLD and retain the fixed safe diagnostic. No production runtime/pointer, app timer, role or API receive is authorized by this source-only sequence.
