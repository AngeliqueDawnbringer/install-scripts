# Standalone worker 3 on an existing cohost (preparation only)

This is a reviewed source candidate for a fresh standalone worker, not a full broker-managed Docker drone or a deployment. The existing PQC HTTPS and web workloads are outside its scope. The intended target currently has no Docker Engine; commissioning is deferred. Do not execute this draft on that host.

## Independent prerequisites for a future commissioning

- Compatible existing Linux Docker Engine from official distribution or Docker packages, installed through a separately authorized host change. These scripts do not install packages, restart the Docker daemon, change host ingress/firewall, or add storage.
- Independent verification of the exact source revision and checksums, prepared in root-owned protected files. The reviewed `worker_oci_update.py` from the existing repository is used **only as imported common signed-envelope/image verification code**, staged as `/root/worker-oci.py`; never invoke its legacy Drone2 installer on the new host. The fresh and updater files would be separately staged as `/root/drone3.py` and `/root/worker3-update.py`.
- Existing trust: a separately supplied authentic API-release public PEM and independently confirmed SHA-256, the authentic existing fleet CA public PEM fingerprint, and local read-only GHCR authentication. No public key, private key or registry credential is distributed by this candidate. No CA replacement or host trust-store import.
- A fresh key/CSR generated locally on the intended host, followed by the existing HTTPS enrollment service and explicit broker owner approval of that exact distinct public-key fingerprint. No existing worker identity is cloned.
- A separately authorized container start, then actual authenticated broker heartbeat and exact image identity before enabling its restart policy or its separate two-minute updater.

## Intended bounded worker

One named standalone container, one labelled dedicated Docker bridge, no published ports or host socket bind, read-only filesystem, unprivileged user, cap-drop ALL, 192 MiB memory, 0.5 CPU, 96 PIDs, bounded logs and only its own read-only secret mount. The signed existing worker supports the existing mail/public passive observation jobs and fixed website TLS checks, with at most five dispatched jobs. It is not a general-purpose remote execution agent; there is no new active scanning capability or arbitrary task profile here.

The distinct timer checks signed production OCI release metadata every two minutes. It rejects older and changed same-order releases, avoids unnecessary worker pulls, checks existing certificate purpose/chain and at least 15 minutes of remaining validity before replacement, and preserves a pending receipt on uncertainty. Only its own exact container is replaced or restored. It never uses the legacy worker's tag, installed baseline, state, timer, or device identity.

Certificate renewal is not implemented by this candidate. A later reviewed use of the existing enrollment renewal mechanism is required before expiry. A successful image build or source test does not verify actual runtime/broker adoption.

## Offline source tests

```sh
python3 -B -m unittest test_drone3 test_worker3_update
```

These tests do not use real registry credentials, call the real enrollment endpoint, install a timer, or start a real Docker container. Actual host compatibility, authenticated enrollment, container isolation, update/rollback and broker receipts remain unverified. No commissioning is approved by this draft.
