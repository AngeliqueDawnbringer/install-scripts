# ADR 008 — Local compute first, isolated escalation to Drone1

Accepted 26 December 2026 for Dawnbringer; amended 29 December 2026 for the owner-authorized last-resort standard hosted screen/browser validation path. This decision adds a validation path. Release authority and the ADR 005 and 007 deployment controls remain unchanged.

## Decision and evidence

1. Select the smallest relevant test for a reviewed, clean Git revision. Run source checks and unit tests on assistant compute first. Preserve passing results for that revision.
2. Run the integration check locally when its prerequisites are available. Fix a failing assertion, invalid configuration or broken build locally. A test failure is never an escalation signal.
3. When a prerequisite is unavailable, record the missing capability, repository, full commit and suite. Resolve local issues when practical. Only the missing integration suite may move to Drone1. Never escalate to evade an access restriction.
4. For a trusted private candidate, inspect the complete diff including workflows, Dockerfiles and scripts. The owner authorizes that exact revision by creating validate/docker/FULL_SHA at the reviewed base and fast-forwarding it once to FULL_SHA. The branch is a one-shot request. Never send fork code, arbitrary commands or unreviewed changes to a persistent runner. Do not reuse the request for a changed head. Check the existing run before retrying. If the push event is unavailable, the owner can explicitly open or retitle their same-repository PR to exactly `Validate Docker FULL_SHA`. A changed head invalidates approval. No synchronize or fork trigger may run the suite. Check the candidate SHA in the summary because a PR event also has a synthetic merge SHA. Restore the descriptive title after the run.
5. The repository-specific Drone1 runner checks the revision and rootless engine, runs disposable tests and writes the result in Actions. It gets read-only contents and no deployment environment, publish credentials, production keys or live mounts. A failed test remains a failure, never an escalation signal. If no run appears, check trigger, permissions, labels and runner availability. An absent, skipped, queued or cancelled run is not a pass. Only for screen, UI and browser validation: if both own compute and the assigned Drone1 path cannot supply the exact missing browser/visual capability, GitHub-hosted standard runners are the last fallback under the existing owner-approved monthly Actions budget. Regular source checks, application or image builds, package jobs, scanner/SBOM jobs, signing, release and deployment are excluded from this standing fallback. Any new non-screen hosted fallback requires separate explicit owner permission even if included compute or verified budget is available. Minimal browser-only fixture preparation within that same isolated job is permitted; it is not permission to move the regular build pipeline. Existing approved public or ordinary CI routes remain unchanged. Verify current account-wide remaining budget, concurrent obligations and the bounded incremental cost before any dispatch; if budget or capability cannot be proved, hold. The fallback runs only the same independently reviewed fixed screen/browser suite and exact candidate revision on a compatible isolated standard runner, with read-only contents and no production credentials, deployment environment or live mounts. No larger/custom runner, no security exception, no automatic duplicate or retry, no increase of the budget.
6. Record the test result with its exact SHA and run link, including the selected compute tier, prerequisite failure reason, exact workflow/job/attempt and actual runner minutes and reconciled cost for any hosted screen/browser fallback. Record unsuccessful and cancelled attempts as well. A reviewer evaluates coverage and outstanding risks. Only the separate release process can publish or deploy. A successful fixture does not establish host state.

## Trust boundaries and recovery

Runner labels route work. They do not isolate malicious code. Limit runner and workflow write access to trusted maintainers. Disable the validation workflow if the trust boundary changes. Never run public PRs on Drone1. Public installer CI remains hosted. A private repository without a commissioned Drone1 runner records that missing capability, then may use only the last-resort standard hosted screen/browser validation path above when exact budget, security and suite compatibility are verified. No shared persistent runner fallback or substitution to evade a required isolation boundary. Keep deployment timers, production branches and scheduled builds unchanged.

For already approved repository-specific persistent Drone1 registrations and their commissioned rootless build engines, ephemeral isolation is a planned improvement rather than an expiry-based release gate. Retain all other controls, never claim ephemeral isolation when it is not established, and review capacity and improvement on 29 June 2027 (Europe/Stockholm). This date is not an expiry or automatic authorization for new registrations, shared runner identities, access, spending, or deployment. Historical assurance evidence remains immutable.

Each job uses unique disposable resources. Cleanup targets only the current job. Record interrupted cleanup for operator review. Never prune the host. Roll back by disabling the additive workflow and reverting the validation files through review.

## Delivery stages and evidence

Use these labels consistently in ADRs, work queues, release reports and status displays. They describe the highest evidenced state of one exact revision or release, not branch names, OCI tags, runner identities or deployment environments.

| Stage | Required evidence |
| --- | --- |
| Development | Source changes or proposed configuration; no deployment claim. |
| Review | Exact revision independently reviewed and approved for its stated scope. |
| Build & Test | Exact revision and immutable candidate image IDs or applicable test outputs; required checks passed. A green build or throwaway signature alone is not publication. |
| Technical Production | Tested immutable release signed by its commissioned release authority; exact signature, scope, revision and registry digests verified. Published and available to the authorized updater; not necessarily active. |
| Live Production | Exact release actually activated on its intended target, with an active slot, command reference or equivalent owned deployment receipt. |
| Verified Production | Independent post-activation checks confirm the exact running identity, relevant health and service behavior at an observed time. Keep the scope and time of the verification. |

Checks may run during Development or Review. Their success does not imply review approval; report each prerequisite independently, even when later-stage evidence exists.

Record the last confirmed stage and any hold, failure or unknown evidence separately. A rollback must identify the newly active revision and be verified again. Evidence about one component or target does not establish another's state. Use not applicable where a source-only artifact has no production release. Missing receipts are unknown, not zero or a successful stage.

The existing staging branch name and approved GitHub environment, workflow, registry and runtime identifiers remain compatibility constraints. A push may trigger the guarded release pipeline; it is not evidence that publication or deployment succeeded. No stage label bypasses review, signing, environment approval, trust, migration, health, rollback or customer isolation controls.
