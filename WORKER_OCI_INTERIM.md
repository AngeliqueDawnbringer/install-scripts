# Interim signed worker image updater (review only)

This candidate is for the existing standalone mail-worker Compose service only. It is not a drone installer, does not change the CA, and does not establish a broker desired-state channel. The production OCI pointer is an explicitly scoped interim transport. The signed release data, exact image digests, and existing independent public-key trust must all verify.

**Do not install or activate from this draft.** Actual target compatibility, independent public-key custody and authenticated registry access must be verified first. No signing key, public-key material or registry credentials are supplied here. Never place registry credentials or private keys in source control.

Tests (offline; no Docker or host mutations):

```sh
python3 -B -c 'import pathlib,worker_oci_update as u,unittest; u.__reviewed_source__=pathlib.Path(u.__file__).read_text(); unittest.main(module="test_worker_oci_update")'
```

If later authorized for the exact target, independently verify the reviewed source SHA-256 against the immutable commit, then stage the script as root-owned, non-writable-by-others `/root/worker-oci.py`. The stage must not be a symlink.

```sh
sudo python3 -I /root/worker-oci.py --preflight
```

The installer requires a separately supplied authentic local **public** PEM and independently confirmed SHA-256; registry access must already be configured locally. It will refuse a missing or mismatched key, invalid signature, release below the reviewed floor, or incompatible current worker. Neither copying the script nor running preflight changes an application release.

Even after source review, installation is a separate authorized operation. The only timer change is the existing worker timer, checking every two minutes. It will not pull the large worker image for an unchanged applied/failed release. An interrupted update with an absent or stopped worker requires manual exact recovery; a pending receipt is preserved rather than guessing or retrying. Do not remove pending receipts to force progress. Broker-selected releases are the intended future replacement of this interim mechanism.

This source review is not an installation, a verified production worker update, or a claim that the target has registry access.
