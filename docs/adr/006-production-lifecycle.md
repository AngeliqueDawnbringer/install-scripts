# ADR 006 — Production ownership, recovery and temporary editorial delivery

Accepted 26 December 2026. Extends the signed production decisions. The staging branches serve live traffic.

## Decision

One controller owns each deployment. Retire dawn-patch@server and the old family updaters once the production timers and application checks pass. Preserve CRL refresh, backups, certificate renewal and Docker. Never run two observers or issuers. Match containers by Compose project, service and full ID. Stop before removal and recheck both managed slots. Never prune volumes. Do not remove the last rollback target.

The API controller captures a root-only checksummed configuration from the active signed slot. Preserve the command, non-root identity, allowed environment settings and mount references. Recreate each socket under its own slot. Validate access denials, route ownership and dependency health. Require distinct blue and green releases before retiring original services. Do not change the admin or standby sockets.

The website signs the Debian nginx digest with the PHP, network and publisher release. Test an inactive cache with the active configuration format, verify live build headers and retain the prior pair. Publisher is a single writer with an independent health gate. Do not run two publishers or put a writer credential in the website. Do not block read-only website fixes on the live publisher. Admin and standby require a verified source, build and service contract before replacement. Record their current image IDs in the private inventory.

## Operator-directed page and article fixes

When Kira is asked to fix a page, edit the source template, route or view in dawnbringer.net and ship through the existing staging push and signed release. For explicitly approved new articles on new.dawnbringer.net, keep the reviewed create request in docs/editorial, pin its SHA-256, unused numeric ID and UTC date in tests/stage_edition.py, regenerate views/staging-editions.json and review the diff. Check the article, archive, home page, links and X-Dawn-Build after promotion. Keep drafts and secrets outside the image. Never replace a database-owned ID through the catalogue. When the publisher returns, verify the matching published record before retiring its temporary entry. Existing database edits stay on the authenticated publishing route. Revert catalogue changes with a new signed commit.

## Database and inventory

Inventory running and stopped Dawn containers privately every day. Compare image IDs with the SBOM scan inputs. Report unowned services. Keep the two PostgreSQL clusters independent. Only consider official postgres:17-bookworm patch images by digest. Verify a fresh backup and isolated restore for each cluster, check extensions and application reads, and require a maintenance window before restarting a single primary. Preserve the previous image and data recovery point. Never run two servers on one data directory. Failed recovery checks block promotion. Major or distribution upgrades require a separate migration. A downloaded candidate is not an applied update.

## Consequences

The application can roll back without a database migration. A single database restart can interrupt traffic. If ownership, durable backups, source evidence or a healthy fallback are missing, leave the affected workload intact and report the gap. A previously enabled legacy updater must not be re-enabled as a fallback.
