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

A first-install invocation performs its exact internal preflight and continues
to the reviewed installation without a second confirmation or handover prompt.
The one sudo invocation is the owner's explicit request to install; request only
a genuinely missing local package credential. Existing service handling stays
outside the installer: never inspect or manage an incumbent for handover,
stop or rewrite it, alter firewall policy, change private permissions or start
dormant utility roles. Independently approved read-only configuration inputs
(such as the Edge Cloudflare Client CA) and real port-binding safety remain
part of the existing private signed adapter, not incumbent-service management.

Distribute the exact reviewed immutable download and its independently supplied
SHA256 checksum, using the existing download-and-verify pattern. Verify the
source manifest, pinned signing key, carrier signature and signed private archive
before execution; do not use a freshly measured hash as its own authority.
The initial Edge download pins the independently reviewed immutable carrier
digest directly; no mutable production tag is assumed or required.
A signed package is not proof of installation or operational health. Existing
first-install collision safeguards and separately reviewed role-specific
lifecycle remain unchanged; an already installed instance is not overwritten
or claimed upgraded by a first-install rerun.
