# ADR 007 — Production lifecycle retries and PostgreSQL migration

Accepted 26 December 2026. Extends ADR 006. Replaces its PostgreSQL 17-only constraint for the two managed clusters.

## Ownership and delivery

Keep the public installer and its disposable CI on GitHub-hosted runners. Private image builds stay on Drone1. A human invokes a versioned bootstrap in the web terminal. The bootstrap pins the controller tree and checks its SHA-256 manifest again in a root-only directory. The initial download trusts GitHub HTTPS. Root code changes require a fresh bootstrap. Git tracks code and decisions, never host credentials, inspection reports or backups.

Reuse the three existing lifecycle timers and service names via systemd drop-ins. Preserve the retirement job, web and API controllers, blue/green slots and Kira's source-based publishing route from ADR 006. Publisher polls every two minutes. Inventory polls every thirty minutes. On error, retry after two minutes with a systemd start limit of eight per fifteen minutes. Record failures in the journal. Retry transient errors, never bypass signed verification or loop a known rejected image. A retry cannot author a new release.

## Publisher and inventory

Require the active HTTPS revision, signed manifest, release order, digest, image revision, reader/writer separation, original secrets and named cache volume. Allow only known image-only Compose overrides. Deploy a single publisher, check health and unauthenticated rejection, recheck public headers and revert the image on failure. This does not prove that an authenticated editorial write succeeded.

Inventory by immutable container ID. Serialize against deployment. Keep private package listings and retain image IDs when labels are missing. Compare administrative application files with local Git blobs where available. Record partial file matches separately. Never manufacture OCI labels or call a file match a signed image. Leave unverified admin and standby images in place until their complete build inputs are known.

## Database maintenance

The nightly window is 03:00–04:00 Europe/Stockholm. Start a cutover before 03:40 and handle one cluster per night. Rehearsals can run outside the window. Prioritize a current-major refresh before a move to 19. Resolve official 17-bookworm, 18-trixie and 19-trixie channels to immutable digests. A newer major needs a new reviewed policy.

Use isolated logical restores on fresh volumes for both patch and major changes. Hold on mismatched database identity, unexpected tablespaces, replication, missing API tables, extension or ACL drift, bad reader checks, insufficient space or downgrade. A live rehearsal does not prove the final data set. Under deployment locks stop the primary, start the original data directory only on an isolated local socket and produce a final restricted checksummed dump containing role credentials. Check exact table counts on the offline restore. Keep dumps, prior volumes and old image tags for recovery. They need protected storage and separate off-host backup. Never prune an original volume.

Record stopping before touching the primary. On failure there, shut down the isolated source and restart the exact original. Record opening before the replacement can accept clients. Once opening begins, hold on failure for operator review to avoid losing writes. A crash during that phase needs reconciliation. Never automatically replay the old data after exposure. Deployment may cause an outage while writers are stopped. A slow restore may require recovery past the window.

The generated Compose snapshot becomes the database definition. Do not run full legacy Compose up against the prior data volume. For maintenance, inspect the root-only transaction and history under /var/lib/dawn-rollout, check the active image, mounts and application health and reconcile any writes before switching volumes. To suspend further runs stop the three lifecycle timers and allow current work to finish. Remove only the recovery drop-ins to restore original schedules after checking database compatibility. Do not reinstate the 17-only checker on a migrated cluster.
