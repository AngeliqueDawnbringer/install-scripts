# Currency by Design

Decision accepted on 23 December 2026. Rollout and host coverage require separate evidence.

## Decision

Start every new component on a current, supported stable release with an identified maintainer, a trusted update source and a tested update path. Check official support dates, licensing and deprecation guidance before adoption. Keep exact versions and immutable digests reproducible. Make the process that refreshes those pins explicit. Never substitute an unreviewed floating tag for maintenance.

The repository maintainer owns lifecycle review for direct and transitive dependencies, embedded tools and libraries, language runtimes, base images, operating systems, databases, CI actions, build and recovery tools. Record the component, supplying channel, support end or next check, owner, update method and rollback in the inventory or change record. Treat an unknown lifecycle as a review gap.

## Release rules

1. Reassess unchanged images daily. Compare the exact installed distribution revision with its vendor channel, including backports. Keep upstream release distance separate. Deduplicate overlapping package-manager observations with evidence of ownership. Trace embedded dependencies to the artifact that can replace them.
2. Prioritise known exploitation immediately. Triage severity, exposure, available fixes and deployment evidence independently. A large version gap alone cannot establish risk. An empty scan or stale feed cannot establish safety.
3. Automate patch and digest candidates within an approved series. Require verified origin, exact revision, passing functional and security tests, a rescan proving the targeted fixes and no new high, critical, unknown-severity or known-exploited findings. Keep unrelated changes separate. Never bypass repository protections.
4. Prepare minor upgrades for isolated testing and review. Require explicit review for series or major upgrades, databases, authentication, permissions, infrastructure, deployment policy and CI changes. End-of-life components require a replacement plan before retirement. Record any temporary exception with a named owner, rationale, compensating controls, approval, expiry and review trigger.
5. Where deployment is authorised, use the signed tested artifact, check health and restore the previous image if verification fails. Close a finding only against the observed running identity and a clean post-change assessment for that finding. Reopen on rollback or recurrence. Keep build, deployment and runtime evidence separate.
6. Monitor missing inventories, skipped jobs, stalled approvals and overdue exceptions independently of the updater. Report the last verified time and next action privately. Never publish host identities, raw inventories or credentials as part of this control.

## Verification here

Check the supported host release, repositories, package signatures and container toolchain before changing installer defaults. Test fresh installation, idempotent rerun, upgrade and recovery on disposable supported systems. Hold changes to trust roots, service permissions, migrations, timers and privileged host operations for operator review.
