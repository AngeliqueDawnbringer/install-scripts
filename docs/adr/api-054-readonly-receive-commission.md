# ADR: API 054.1 read-only receive check for the signed Edge source

**Status:** Reviewed candidate; installed source, receive outcome and adoption are separately observed facts.

The fixed 054.1 compatibility check is the narrow read-only successor to the held source in the fixed-target receive scope ADR. It binds the exact signed 054.1 target receipt and the corrected signed Edge #62 source lineage, not an arbitrary supplied digest, latest tag, or the failed historical #61 source. The historical 044.1 checker bytes are unchanged. Only the standalone 054.1 check is enabled; source apply, runtime adoption, first-target activation and rollout remain held.

Candidate installer head `7ef98c24fda753b3f5b05281d439687d9746cb83caa1552be0bfaec2ccccd563` passed the four focused offline read-only adapter tests both in normal and optimized Python. Its ordinary Dawn checks run 53152709973 passed all seven jobs (checks, five runtime fixtures and private review). This proves the candidate check and its test fixtures, not the owner's installed source or a running 054.1 service.

## Operator sequence

Use only the immutable normally published installer revision after the protected pipeline and its file checksum are verified. The exact reviewed `install-app-route.sh` SHA-256 is `b305d483454fab1215dce055518b3625705be69f9264e8cdaf6304cdc23afdf7`. After the separately authorized Edge source installation and exact installed-source readback have actually succeeded, download the verified installer file into the home directory and run the following separately:

```sh
cd "$HOME" && printf '%s  %s\n' b305d483454fab1215dce055518b3625705be69f9264e8cdaf6304cdc23afdf7 install-app-route.sh | sha256sum -c -
sudo bash "$HOME/install-app-route.sh" api --receive-check-054 --debug
```

Normal invocation omits `--debug`; `--verbose` is also available. Do not combine verbosity flags. The check requires the existing authoritative paused-source and lock state, exact Edge ABI 1 and distinct authenticated active/retained runtime pair, root-private owner vault and signed incumbent evidence, locally cached immutable 054.1 carrier and roles, and the reviewed capacity/mount plan. It uses a temporary extraction directory for the verified checker; it does not pull missing images, create or replace running containers, alter app timers, change database contents, publish a pointer or apply source. If anything is unavailable or inconsistent it holds. Do not force the prerequisite by deleting locks, ignoring integrity failures, bypassing expiry or replaying older installer/apply commands.

The fixed diagnostic stages distinguish paused source and locks, Edge identity and retained pair, owner custody and incumbent, cached target and mount plan, and final readback. Record the actual terminal result and last fixed stage; do not share raw credentials or untrusted private values. A successful read-only check is evidence for later separately reviewed adoption, not permission to activate the API/broker runtime or deploy 054.1.
