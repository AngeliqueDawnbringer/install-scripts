# Standard production installer interface

**Decision.** A first-install production role has one reviewed downloadable
shell entrypoint, following the existing signed package bootstrap pattern.
Use the established `install-<role>.sh` naming and a short invocation under
sudo, with the independently commissioned public signing key pinned in the
reviewed source when available. Verify exact public key DER and PEM bytes; do
not repeat first-time fingerprint confirmation for a pinned key. Reuse an
existing explicitly scoped local credential only for the same approved role.
Request any genuinely missing credential locally and silently; never put tokens, keys, private
routes or private payload contents into a public script, command line or log.

The shell may delegate to reviewed internal code, but the operator should not
manually assemble a release archive, calculate a trusted hash from downloaded
bytes, construct internal commissioning JSON, or repeat the same checks.
Use the existing authenticated private registry, verify the release signature
and exact scoped immutable image/package/evidence identity before extraction,
and mechanically create local commissioning inputs from independently approved
evidence. Never accept a newly measured digest as its own approval.

A first-install invocation must give a clear preflight outcome, stop on missing
evidence or incompatible state, and distinguish preparation from actual start.
A manual separately authorized incumbent handover remains outside the script:
never stop or rewrite an existing service, alter firewall policy, change private
permissions or start dormant utility roles simply to make preflight pass.
A signed package is not proof of installation or operational health.
Internal implementation and separately reviewed role-specific lifecycle remain
unchanged by this interface decision.
