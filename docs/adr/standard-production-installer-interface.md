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
and derive the exact approved local configuration internally. Never accept a newly measured digest as its own approval.

A first-install invocation performs its exact internal preflight and continues
to the reviewed installation without a second confirmation or handover prompt.
The one sudo invocation is the owner's explicit request to install; request only
a genuinely missing local package credential. Existing service handling stays
outside the installer: never inspect or manage an incumbent for handover,
stop or rewrite it, alter firewall policy, change private permissions or start
dormant utility roles. Independently approved read-only configuration inputs
(such as the Edge Cloudflare Client CA) remain part of the private signed
adapter, not incumbent-service management. Edge only is a drop-in replacement:
no port occupancy probes or incumbent inspection are performed during install.
The signed Compose policy is restart: unless-stopped, as used for Dawnbringer
and TechShift. Docker owns binding and retry behavior; an installed/restarting
gateway is not an operationally healthy gateway. A manual Docker stop remains
stopped. The operator controls the incumbent outside the installer. Other
production role installers and their existing collision safeguards are unchanged.

Distribute the exact reviewed immutable download and its independently supplied
SHA256 checksum, using the existing download-and-verify pattern. Verify the
source manifest, pinned signing key, carrier signature and signed private archive
before execution; do not use a freshly measured hash as its own authority.
The initial Edge download pins the independently reviewed immutable carrier
digest directly; no mutable production tag is assumed or required.
A signed package is not proof of installation or operational health. Existing
first-install ownership safeguards and separately reviewed role-specific
lifecycle remain; an already installed instance is not overwritten
or claimed upgraded by a first-install rerun.

The Edge installer accepts exactly one optional owner-selected mode: `sudo bash edge.sh --normal` or `sudo bash edge.sh --strict`. With no flag, the signed private adapter preserves existing known mode; first install or explicitly unknown legacy state defaults to normal. Repeated, combined or unknown flags are rejected before host work. The public launcher forwards only that fixed selector to the signed private adapter after immutable carrier/source verification. It does not choose routes, credentials, domains, ports or restart behavior. Normal reruns with identical signed source can apply a mode-only change without restarting the gateway, subject to the private adapter's actual verified admission. The mode-aware launcher pins the independently reviewed signed successor. Forward a mode only to the exact approved mode-aware archive; never repin to an unsigned package or use an older carrier to claim strict mode. The signed successor is not evidence that the owner has activated the runtime.

Existing application controllers adopt the signed shared Edge route interface with the single reviewed command `sudo bash install-app-route.sh web|jeanie|tino` (choose one role). This one-time source exchange must authenticate the exact installed Edge source and healthy current dynamic route proof before and after the locked exchange; leave the existing role timer and service paused. No route reload, service start, unrelated controller, or permanent Edge version pin is introduced. Actual runtime adoption and timer resumption remain separately verified.

A settled failed Edge maintenance oneshot is not a running updater. The normal signed source-only migration may proceed only when the exact systemd unit is an inactive/dead or failed/failed oneshot with both MainPID and ControlPID zero, stable readback under the existing locks, and the original source/history and healthy gateway proof intact. The installer does not reset or stop the service; it retains the existing timer disable/exchange/enable transaction.

The Web adopter also recognizes the exact owner-installed signed-hardening receiver from `review/pipeline-hardening-dec26` (commit `c68d43fb493ef1904bb79a96291c5b3f3406baf86359114c642852dddea96e4c`, source SHA256 `ba4bf22980b239a8347e4957d3e4862b7d26652a0ff4bb3e4a6f1bb44147d3c1`). Preserve its signed hardening selector and existing systemd profile behavior only for a verified current active release after normal controller update, never adoption status or rollback. Existing shared lifecycle retirement and publisher timers remain separately held; they are not unrelated to Web and must be reconciled before resuming.

The API fifth-route compatible Edge successor is an exact source migration for an already adopted signed v2 Edge runtime. Use the same checksum-verified launcher and no-argument invocation to preserve the installed mode (or the existing explicitly selected mode flag). Its verified source adoption does not replace the running gateway, move the production pointer or activate the API. Before any API route advance the normal protected controller must independently prove two distinct compatible v3 runtime generations and actual mounted socket identity; a native fixture is not deployed-generation evidence. Fresh installs of this migration-only archive hold rather than treating it as a new first-install package.

## Diagnostic behavior and release review

Every operator-facing installer, updater, diagnostic and installed tool must report an actionable, bounded stage and reason by default, including on failure. `--verbose` adds safe operation progress; `--debug` includes verbose output and sanitized diagnostic evidence. Never expose credentials, command arguments containing secrets, private payloads, raw tracebacks, or unbounded output. Reject unknown or duplicate flags before host reads or mutation. All modes preserve the same admission, safety, and exit semantics.

**Lesson learned:** A generic HOLD hid recurring shared-lock contention and was mistaken for a retained-image failure. Report the exact typed cause (for example LOCK_BUSY) and distinguish incomplete evidence from failure; bounded retries may only repeat a known pre-operation contention and must release acquired locks before waiting. Do not retry unknown or partially applied mutations.

**Release review:** Every new or changed operator entrypoint must include positive, failure and invalid-flag regressions in the existing registered ordinary CI suite. Independent review must verify default stage/reason, verbose/debug behavior, sanitization, exit status, and unchanged safeguards before a new diagnostic or installer is published. A green report without these cases is insufficient; hold the release until the evidence exists. No new framework or separate test workflow is required.
