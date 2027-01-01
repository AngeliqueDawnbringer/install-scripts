# ADR — Adopt Web resource ceilings through a paused source transition

Status: proposed 1 January 2027. Source publication, host adoption and actual runtime resource verification are separate gates.

## Scope

The approved Dawnbringer Web ceilings are 512 MiB per website slot, 128 MiB per cache slot and publisher, and 1 GiB for PostgreSQL. PHP-FPM remains at eight children. The Web controller stages only the website and cache; the shared database and publisher retain their existing lifecycles and require separate resource-only adoption. The cache connection profile is likewise separate. A source adoption does not change any running container or prove its memory ceiling.

## Decision

Use the existing normal installer distribution and its Web-only controller source adoption, not a standalone host mutation. Before an authorized adoption, the owner must have the canonical Web timer disabled and inactive, the canonical service settled as a oneshot with no running/control PID or queued job, and no competing legacy activation or unresolved route operation. The installer observes those conditions; it does not change the timer or start the service.

The adopter verifies the exact signed Edge ABI1 source and member closure, the admitted incumbent controller and stable existing route under both existing app locks. It saves the incumbent source, durably records an intent before replacing the controller, and repeats exact source/state/route and paused-service checks after replacement. Only the canonical committed receipt with no unresolved intent permits the new controller to execute. The historical Edge manifest and approved predecessor are bound into that receipt; subsequent compatible Edge releases are not required to retain the historical source bytes.

A known failed replacement may restore only the exact saved incumbent under the same verified paused state and locks. An unknown source, changed state or late failure retains a sticky hold. A committed marker is not a health or deployment receipt, and an interrupted transaction must not be blindly repeated or made successful by removing its intent. Keep the timer paused and reconcile the exact source, saved incumbent, intent and current route evidence before any further action. Neither this decision nor the installer grants permission to bypass those checks.

## Verification and release

Only an independently accepted source change and ordinary native checks authorize further consideration. A separate isolated Web resource rehearsal must verify the image, configured memory and effective cgroup ceiling for all six disposable roles, and preserve health and reverse cutover. It does not prove that the existing production database, publisher or slots have been resized.

After a separately authorized successful owner-local source adoption, normal signed staging of a new website/cache slot applies each approved ceiling, retaining any smaller existing configured limit. Before start the controller verifies the exact image and memory configuration, and afterward verifies the running container's effective cgroup limit. Retained rollback containers are not modified; subsequent normal stages or separate reviewed adoption are needed before claiming both installed slots meet the matrix. No automatic timer enable, database change, publisher replacement or host resource mutation follows from this ADR.
