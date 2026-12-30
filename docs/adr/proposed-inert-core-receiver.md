# Proposed: exact inert independent core release receiver bootstrap

**Review-only. No host install, signer, runtime adapter, deployment, ref change
or CI run.** Original deadline 1798250217 (26 December 2026 02:56:57
Europe/Stockholm), never extended.

## Exact predecessor and delivery constraint

Installer main 67438ce67132bf95675af25717cb7ff2f047e53d562f6403578ca93570e02c7f
contains site.py raw SHA256 70262bc7c85fe88dbf97824cf6ff411ebd7be430984674dfc89c150027380275,
current agent-release predecessor 148d359e… to 70262bc7… and the unchanged
workflow raw SHA256 62a578d546e4f317c3afc9ea76fa3a99ee209955e22fb077236105e70af3cc24.
Exact current main push run 51524274920, run number 211, succeeded. This
proves source CI only, not the actual installed dev.py or running services.

The old independent site tick calls poll only. The old API tick calls
check_window_update after API and other work, and can fail before reaching
it. A combined host with an active opt-in API tick *may* receive the new
site.py through the existing exact trusted installer workflow. An isolated
website host cannot be assumed to receive it automatically. Never require
the API or broker to be reachable to bootstrap the website.

The reviewed successor embeds the inert receiver in site.py because the
old updater downloads only that file and checks the existing exact
manifest/workflow/CI identity. It rechecks the exact current trusted
repository, main push success, actor, workflow ID/path/hash, exact
predecessor SHA, candidate bytes and checksum line before writing.
The original local deadline and automatic opt-in must match. A separately
explicit one-time website-only invocation may use the original existing
site marker/deadline even without an automatic API opt-in, but never creates
or changes release-window, migration approval, role marker, unit or timer.
Both routes require the known 70262bc7… installed predecessor, root-owned
files, fixed locks, no pending runtime switch and exact readback. The
bootstrap preserves predecessor bytes and a private pending/committed
receipt. It installs no runtime software or generic command capability.
Worker hosts reject this server-only package; existing worker code remains.

The one-time explicit invocation is **not ready for the owner until the
exact candidate is the reviewed trusted main push with successful
unchanged workflow and actual installed predecessor confirmed**. At that
time use one root-owned artifact verified against the exact published
SHA256, followed by its fixed `--bootstrap-core-receiver` entrypoint.
Do not download or execute an unreferenced review object, a moving branch
or a private artifact using private credentials in public installer source.
A manual invocation does not authorize any future runtime installation.

## Independent identity and private baseline

The website, API and broker are separate release purposes with separate
locally pinned Ed25519 public keys. Shared legacy API image/DB and host
placement may exist but grant no cross-role release authority.
The broker's workload catalogue/approval authority is not a core
software release signer. Website release targets are cache, website and
publisher; API targets are public and observer; broker target is only the fixed core broker service. Enrollment intake,
review, issuer and notify are read-only sibling evidence, not release
targets. Databases are never targets.
The bootstrap has no deployment adapter and `CORE_DEPLOY_ALLOWED=False`.

The root-only receipt directory is `/opt/dawn-dev/core-receiver`. Each
role independently captures a bounded double-read baseline from the
exact current managed stack and local rootful Docker socket: fixed project
and service labels, actual immutable running image IDs, hashed private
container identity, started time, Docker config-hash, fixed Compose
file digests, actual installed package/runtime version, actual cache
configuration digest, FPM and publisher configuration digests, actual
PostgreSQL image/version and hashed fixed volume identity. The website
also requires exact loopback binding. The API/broker independently include
the fixed database snapshot, not credentials or rows. Current labels,
known Compose path and actual config digests must match; unknown state is
held, never fabricated. No raw inspect environment, command line, log,
credential, DB query/customer data or machine-ID value is returned.
Every receipt lives root0600. The private baseline binds a hashed local
machine identity, exact role and stable state digest. Collection before
legacy site/API runtime work is independent and failure cannot authorize
or block a different role. A role-specific `--core-baseline` command
can refresh its private receipt; it prints only the role and digest.
Do not publish the private receipt or infer live deployment from it.

The fixed `--core-stage ROLE` accepts only the root-local role.offer.json,
role.release.der and role.consent.json. No generic fetch path, shell,
script, artifact URL, secret or root command is accepted. A canonical
manifest is signed by the specific non-reused pinned Ed25519 public key,
binds role/repository, approved image digest map, source revision,
contract hash, fresh exact baseline and node, sequence and expiry within
original deadline. Local owner consent binds the exact manifest/key/
baseline/sequence/expiry and explicitly stage_only true/deploy false.
The stage receipt is inert evidence only. An exact unchanged state may
refresh only the private baseline's observed time: the complete prior
receipt structure, role, node, state bytes/digest and monotonic clock must
match. Measured drift, corruption or backwards clock holds pending an
explicit new observation and matching consent. A successful signed review
may be replayed idempotently only if its existing receipt matches all
fields and deployment remains false; receipt drift is held.

The fixed website-only `--core-discover-website-stage` discovers only
already-provisioned website.offer.json / website.consent.json /
website.release.der in the protected local directory. Missing input is
held; it does not fetch, call API/broker, install a timer or create any
authority. It is not wired into the old site/API poll and does not imply
automatic installation of the first receiver. Actual permanent website
release discovery, signed delivery and cache-only activation operator
remain separate approvals and verified host receipts.

No signing key, private artifact
identity, owner consent or network delivery is in this public repository.
A separate reviewed role-specific isolated release adapter, exact
owner-approved signer/pinned key, actual private delivery channel,
candidate build/scan, runtime compatibility, rollback and health receipts
are prerequisites before any real core redeployment.

The source is tested offline through the existing trusted workflow's
unchanged test_staging/test_monitor paths. 255 tests passed locally against the exact current-main baseline,
including eleven new cases (real ephemeral Ed25519 signing, wrong role/DB/
predecessor/expiry/CI, exact website-only atomic swap, same-state baseline
refresh and drift/clock hold, fixed website-only inbox and inert replay,
strict broker-core-only signed image scope)
and old suite. New site.py length is within existing 262144-byte fetch
cap; only the fixed dev.py diagnostic cap is aligned to that bound and
the monitor's reviewed digest is updated. Other diagnostic limits remain.
Actual Docker/systemd/runtime reads and public CI are not invoked here.
