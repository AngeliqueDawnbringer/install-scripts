# Fixed-target API receive check — read-only scope

The fixed-target receive check is a compatibility and evidence boundary, not an installer or updater. It is intentionally held until independently reviewed current evidence is available. The previously supported receive target and its controls remain unchanged.

A reviewed target must bind the exact signed release payload, carrier and all cached role image digests/configuration identities. Verify the trusted installed source and package custody against the reviewed source manifest, the fixed target receipt, and the canonical runtime profile in both relevant role image configurations. Missing, stale, mixed or foreign evidence is a hold; do not substitute a mutable tag, infer a target from the latest build, or claim a host deployment from publication alone.

The read-only check must not pull an image, apply a source package, create or replace a container, change role access, write database state, move the production pointer, change timers or apply a rollout. Normal, verbose and debug diagnostics may identify the failed stage or bounded reason without exposing credentials, local private paths, raw untrusted output or sensitive values. A successful receive check alone is not activation approval.

The source-only tests verify the held path and diagnostic contract. They do not prove actual local cache availability, source custody, selected production role identity, or rollback. Actual local evidence, independent review and the existing approved adoption path remain separate prerequisites. Keep both activation flags false until the explicitly authorized successor is reviewed.
