# Dawnbringer and TechShift operator instructions

Read [builder ADR 011](https://github.com/AngeliqueDawnbringer/dawnbringer-builder-setup/blob/main/docs/adr/011-operator-access.md) before changing commissioning, credentials or deployment. This applies to scripts and answers.

- Never require GitHub CLI, its login state or extensions on WSL, Drone1 or production.
- WSL accepts full blocks. Use Python and HTTPS or browser setup. Reprint commands with ts-key.py --console from the existing public key. Never regenerate keys as a retry.
- Drone1 is the Debian Hyper-V builder. Use customer-specific runners, workflow tokens and separate signing identities.
- Production is the shared Debian server behind nginx, outside Hyper-V. Use the console, each paste under 120 characters. No inbound SSH, SCP, manual archive transfer, source builds or private checkout.
- For TechShift production use the pinned public installer, verified public key and a dedicated classic PAT with read:packages only. No repository token. Do not reuse Dawnbringer credentials or put secrets in commands.
- Verify build, signed publication, installation and live activation independently. Preserve existing traffic during commissioning.

For Actions verification query the REST branch run list, match the full head SHA, event and workflow, then inspect jobs, runner names and release logs as specified in ADR 011. An empty commit lookup is inconclusive. Use API evidence before browser access. Never ask for a new token to diagnose a missing build. Keep the Drone1 runner container's capabilities separate from the host's. The production host requires Compose even if a builder lacks it.

- For every installer, updater, diagnostic and installed tool, enforce the diagnostic behavior and release review in [the standard production installer interface ADR](docs/adr/standard-production-installer-interface.md#diagnostic-behavior-and-release-review): actionable default stage/reason, `--verbose`, sanitized `--debug`, no bypass of safeguards. Independently verify registered ordinary CI success, failure and invalid-flag regressions before publishing any changed or new entrypoint.
