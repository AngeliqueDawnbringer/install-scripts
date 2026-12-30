#!/bin/bash
# Check-only offline fixture allocator commissioning preflight.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
mode=check;level=normal
for arg in "$@"; do
 case "$arg" in --check) ;; --apply) mode=apply ;; --verbose) level=verbose ;; --debug) level=debug ;; *) printf 'Fixture allocator HOLD: usage --check [--verbose|--debug]\n'; exit 1 ;; esac
done
hold(){ printf 'Fixture allocator HOLD: %s\n' "$1"; exit 1; }
[[ $mode == check ]] || hold 'installation not commissioned; no changes made'
[[ $EUID == 0 ]] || hold 'run check with sudo on the dedicated builder'
[[ $(hostname -s) == drone1 ]] || hold 'dedicated Drone1 only'
[[ $(id -u dawn-ci-build-web) == 1001 && $(id -g dawn-ci-build-web) == 1001 ]] || hold 'runner account identity differs'
[[ $(id -u dawn-image-build) == 1002 && $(id -g dawn-image-build) == 1002 ]] || hold 'builder account identity differs'
[[ $(id -u dawn-ci-build-proxy) == 989 && $(id -g dawn-ci-build-proxy) == 989 ]] || hold 'proxy account identity differs'
group=$(/usr/bin/getent group 1001) || hold 'runner group missing'
IFS=: read -r gname gpass gid members extra <<< "$group"
[[ $gname =~ ^[a-zA-Z0-9_.-]+$ && $gid == 1001 && -z ${extra:-} && ( -z $members || $members == dawn-ci-build-web ) ]] || hold 'runner group scope differs'
[[ $level == normal ]] || printf 'PASS dedicated account/group identities; no native peer claim\n'
for p in /srv/dawn-edge-fixture-leases /var/lib/dawn-edge-fixture-ledger /etc/dawn-edge-fixture-allocator /opt/dawn-edge-fixture-allocator /run/dawn-edge-fixture-allocator /etc/systemd/system/dawn-edge-fixture-allocator.service /etc/systemd/system/dawn-edge-fixture-allocator.socket; do
 [[ ! -e $p && ! -L $p ]] || hold 'existing configuration requires review; no changes made'
done
printf 'PASS proposed new protected path scope; no existing manual scratch changes.\n'
hold 'actual native transport, protected ledger denial, offline issuer and exact deployment review required; no changes made'
