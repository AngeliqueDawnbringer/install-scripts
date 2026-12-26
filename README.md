# PostgreSQL 19 upgrade review (not a migration)

Two independent database hosts: website (`web`) and API (`api`). The fixed official Docker Library target is PostgreSQL 19.0 Debian Trixie, with a pinned registry digest.

## Step 1, read-only host preflight

After independently verifying the downloaded script hash, save it locally and run `sudo python3 pg19-review.py preflight web` on the website database host, and `sudo python3 pg19-review.py preflight api` on the API database host. Only the exact unique healthy running PG17 role, expected named volume, actual image ID, free space and read-only SQL inventory are inspected. Keep the output private. **Do not publish this output to any web root, public URL, GitHub or public status page.** ACLs and role attributes are represented by digests. Nothing is dumped, changed, restarted, pulled or installed.

## Step 2, separately approved disposable rehearsal (not yet run)

Do not run until the owner has independently acquired a full private encrypted-storage backup of the specific expected database and global roles, verified exact protected custody, checked free storage and RAM, and chosen the separate rehearsal. The existing partial API periodic backup is unsuitable. Use the actual source PG17 container's `pg_dump -Fc` without exclusion options; obtain `pg_dumpall --globals-only --no-role-passwords` separately. Preserve actual existing sealed credentials separately; never place them in this review directory or output. Capture source snapshot/identity and exact dump/global SHA256 immediately at acquisition. A final cutover requires a new quiesced full backup/restore and actual row/application checks.

The script accepts only pre-existing root-owned protected input paths `/var/lib/dawn-pg19-rehearsal/{web|api}/database.dump`, `globals.sql`, `manifest.json`, with mode 0600, single link, protected ancestry. Create the directory on independently verified encrypted storage. The manifest is an object containing exactly `source` (the complete preflight JSON), `dump_sha256` and `globals_sha256`. Treat this manifest as a local self-reported binding, **not an independent backup provenance receipt**. The allowed role and database inventory must match, every expected simple ordinary table must appear as a dump table-data entry, and the archive digest is checked both before and after restoring. The TOC check cannot prove the actual complete row contents or the consistency of the source capture.

Separately pull the exact pinned official image only after owner approval. With the verified private inputs in place and adequate host capacity, `sudo python3 pg19-review.py rehearse web` or `... rehearse api` creates a random uniquely labelled fresh local volume and an isolated network-none, no-pull target container (2 GiB memory/no extra swap, one CPU, no bind of the live database, socket, secrets or host directory). It uses the new image's `/var/lib/postgresql` volume layout, restores role globals without secrets and the full custom dump, compares the projected role/ACL/extension/database inventory, and stops only the exact disposable container it created. On failure it holds and retains evidence; no deletion of volume/container. Never retry by changing source/target identities or enabling network.

A successful experimental restore does not imply full backup lineage, row equality, application compatibility, current live database identity, production health, deployment, or cutover authority. The receipt explicitly says these are not verified. Any mismatch is a HOLD; do not suppress it. No actual Docker or PostgreSQL rehearsal has been performed by the author or reviewer.

## Local synthetic source validation

`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_pg19_review` (9/9 author and independent mock tests). Actual official target-image entrypoint, engine, PG SQL/restore, roles and data must be tested separately on a disposable target before any live decision. Old PG17 volume must be preserved unchanged; rollback is straightforward only before new writes, otherwise reconcile.
