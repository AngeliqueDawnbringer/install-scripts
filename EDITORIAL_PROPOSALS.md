# Private proposal preparation contract

This is an offline helper. Version 1 accepts only title, summary and a validated private cover reference. It cannot authorize body changes, write a database, publish, or define the authentication of a service. A human-review callback must represent an authenticated person and a separate trusted article-owner lookup must resolve the current owner. The caller must lock the assignment and draft through a state transition and enforce the same authority in the server-side ledger; this helper does not persist a decision.

Version 1 binds an immutable edition, media revision and proposal digest. The idempotency key is scoped to the authenticated principal by the caller. A client-envelope digest must never substitute for the server's own ledger/decision digest or an attested delivery receipt.

## Separate prerequisite for mechanical body-diff staging

A future body-diff lane is not an allowed Version 1 field. Define its canonical source bytes and digest explicitly before accepting any body patch. A trusted private service must pin the current article, edition, media revision and canonical source digest. It must verify the exact authorized change set, its expected old text, the proposed digest, and the final approved server-ledger revision. Recheck all bindings and current ownership inside the eventual transaction; preserve IDs, dates, paths, unrelated bytes, code examples and media unless separately approved.

Keep the private comparison and any body data inside the private workflow. Apply only bounded mechanical changes identified by unambiguous exact source positions and expected text; reject ambiguous, stale or overlapping changes and changes that could modify markup, links or unrelated semantic content. Preserve the before/after comparison for the exact human-approved change set. Source or approval changes require a new comparison and review, not a retry of an old approval. Do not fetch or expose secrets, media payloads or unpublished article HTML through public paths.

Synthetic verification should include: exact approved text replacement; duplicate occurrence with ambiguous target; stale source digest or edition; changed media; ownership transfer; changed proposal digest; repeated request with conflicting key; unchanged markup, code and article metadata; and transactional rollback with no public effect on failure. Authentication, private storage, transport attestation, server-side staging writer, recovery and release gates are separate implementation and verification work.
