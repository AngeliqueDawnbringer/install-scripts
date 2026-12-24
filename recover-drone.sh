#!/bin/bash
# One-time recovery for a dedicated Dawnbringer compute worker: incorrect installer source paths.
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin DOCKER_HOST=unix:///var/run/docker.sock LC_ALL=C
unset DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROJECT_NAME BASH_ENV
fail(){ echo "Recovery stopped: $*" >&2; exit 1; }
[[ $EUID -eq 0 && ${1:-} == --resume ]] || fail 'Use sudo bash recover-drone.sh --resume'
exec 9>/run/dawn-drone-bootstrap.lock
flock -n 9 || fail 'Original installer is still running'
[[ -d /opt/dawn-bootstrap && -d /opt/dawn-fleet && ! -L /opt/dawn-bootstrap && ! -L /opt/dawn-fleet ]] || fail 'Unexpected existing state'
for x in /opt/dawn-api /opt/dawn-broker /opt/dawn-dev/api /etc/systemd/system/dawn-fleet.service /etc/systemd/system/dawn-orders.service /run/dawn-reprovision; do
    [[ ! -e $x && ! -L $x ]] || fail "Unexpected path: $x"
done
for x in /opt/dawn-fleet/worker/fleet/{bridge.py,reset.sh}; do
    [[ ! -e $x && ! -L $x ]] || fail "Not the expected partial installation: $x"
done
systemctl is-active --quiet dawn-vault.service || fail 'Encrypted vault not active'
systemctl is-active --quiet docker.service || fail 'Docker not active'
for x in /srv/dawn-vault /var/lib/docker /var/lib/containerd /etc/dawn-fleet; do
    mountpoint -q "$x" || fail "Required mount missing: $x"
    [[ $(findmnt -n -o MAJ:MIN -T "$x") == $(findmnt -n -o MAJ:MIN -T /srv/dawn-vault) ]] || fail "Vault mount mismatch: $x"
done
[[ $(docker info --format '{{.DockerRootDir}}') == /var/lib/docker ]] || fail 'Unexpected Docker root'
containers=$(docker ps -aq)
[[ -z $containers ]] || fail 'Containers already exist; do not overwrite'
[[ -s /etc/dawn-worker/worker.crt && -s /etc/dawn-worker/worker.key && -s /etc/dawn-worker-enrollment/binding ]] || fail 'Worker enrollment incomplete'
[[ -z $(find /opt/dawn-bootstrap /opt/dawn-fleet -type l -print -quit) ]] || fail 'Unexpected symlink'
echo 'Checking the original pinned worker source and installed files...'
 (cd /opt/dawn-bootstrap; sha256sum -c --strict --status <<'CHECKSUMS'
ec88b6f00f0dff74f80b4191bd1529b1a12d65e2d0a3cb14302660d0ac24d9e8  memory.sh
d3b966ed8d4e323657cd320521d64711c6268b0858b3f40880327f9184bb48dc  observe.py
9d1bf2fa56fe2c03c2b1b1b5caecb3b8a6d8d63bfdfde4c105291ea87839cfa8  worker/client.py
5730a72c7bfc08c2b0cfc49fd1f01d0a5f07d4b3a3c6799b3d3b59407e32469b  worker/enroll.py
673d8980d2ce00938a2a6112a47e92e0974f76a805cd13d221e465e5cb955cb1  worker/fleet/.dockerignore
15d36ed082ffb0adac2883b39720352d70dd1618da8928f1fa41958ee2a1737e  worker/fleet/Dockerfile
7cf3bb62c6723470305121802b33d13ab9d1b32d26635048291354ac57dae4ee  worker/fleet/Sitefile
c1eb30c5f4fda73c26712df060c95a29ff6b8830a25122d040724c51cbc50181  worker/fleet/Sitefile.dockerignore
4441f36d9749288a56998c0a01346735c357a94b02dc97ccd9ee0b2dab9a8fba  worker/fleet/bridge.py
9c36eefb2d1992e955668d124f000007f0ba9754694c8f2cf1a9c646e18e9fb4  worker/fleet/compose.yaml
e0f34da597d36bb70bd3601e64cadcf4096173b9158933e254eada858116c182  worker/fleet/control.py
5ec25ee94425bcc56179833d1d1628a11b7a2a2c0e00441d21f9886cfa0a0122  worker/fleet/credential.sh
9bde3562c9b14b1b1778266fc50190f221633add607088c97d2c2e5cc71aaf06  worker/fleet/enroll.sh
b0fb83c21b1dd92c3c7b8c3f51e246ce020d73ad673107c83e96ee9f6f44adfd  worker/fleet/gl.sh
83f518359c32ecb6ec45832346ef57cee3969d6d2992f7725b8e9e129c128d98  worker/fleet/install.sh
650b7893cc66d15e52b907be2e8f0e823132730e935168658f1792b5ed54e2a1  worker/fleet/launch.sh
764d0837b478775dae41a5f42735bcd0d7fba9623dd848da9f331ac047ac2b21  worker/fleet/orders.py
84ff441961943d39af2fef64ebffcc652d29b71e4e0339b0a01e3bdc66fa16c0  worker/fleet/permit.py
00b31028d5cbc9f9b1dee4ac6cc33bc99c169c8bb6f45e6110590555c06c072a  worker/fleet/reset.sh
b70d47b78c75381f2cec9c4d9c8beaa92b8fe3dd5739794e6aaa5058957e0369  worker/fleet/sshd_config
580f3e898893e08777b564fd54cee6cec76fa5682cd83d5104eba3aee5cc3a34  worker/fleet/supervise.sh
d4f67bf2320fe11954109b4982dfdae03fb828f36b2313ad61990fe5a97b1dd9  worker/node.py
CHECKSUMS
) || fail 'Source or partial installation differs from the reviewed revision'
 (cd /opt/dawn-fleet; sha256sum -c --strict --status <<'CHECKSUMS'
d3b966ed8d4e323657cd320521d64711c6268b0858b3f40880327f9184bb48dc  observe.py
5730a72c7bfc08c2b0cfc49fd1f01d0a5f07d4b3a3c6799b3d3b59407e32469b  worker/enroll.py
9d1bf2fa56fe2c03c2b1b1b5caecb3b8a6d8d63bfdfde4c105291ea87839cfa8  worker/client.py
d4f67bf2320fe11954109b4982dfdae03fb828f36b2313ad61990fe5a97b1dd9  worker/node.py
673d8980d2ce00938a2a6112a47e92e0974f76a805cd13d221e465e5cb955cb1  worker/fleet/.dockerignore
764d0837b478775dae41a5f42735bcd0d7fba9623dd848da9f331ac047ac2b21  worker/fleet/orders.py
e0f34da597d36bb70bd3601e64cadcf4096173b9158933e254eada858116c182  worker/fleet/control.py
84ff441961943d39af2fef64ebffcc652d29b71e4e0339b0a01e3bdc66fa16c0  worker/fleet/permit.py
9c36eefb2d1992e955668d124f000007f0ba9754694c8f2cf1a9c646e18e9fb4  worker/fleet/compose.yaml
15d36ed082ffb0adac2883b39720352d70dd1618da8928f1fa41958ee2a1737e  worker/fleet/Dockerfile
7cf3bb62c6723470305121802b33d13ab9d1b32d26635048291354ac57dae4ee  worker/fleet/Sitefile
c1eb30c5f4fda73c26712df060c95a29ff6b8830a25122d040724c51cbc50181  worker/fleet/Sitefile.dockerignore
b70d47b78c75381f2cec9c4d9c8beaa92b8fe3dd5739794e6aaa5058957e0369  worker/fleet/sshd_config
9bde3562c9b14b1b1778266fc50190f221633add607088c97d2c2e5cc71aaf06  worker/fleet/enroll.sh
b0fb83c21b1dd92c3c7b8c3f51e246ce020d73ad673107c83e96ee9f6f44adfd  worker/fleet/gl.sh
650b7893cc66d15e52b907be2e8f0e823132730e935168658f1792b5ed54e2a1  worker/fleet/launch.sh
580f3e898893e08777b564fd54cee6cec76fa5682cd83d5104eba3aee5cc3a34  worker/fleet/supervise.sh
CHECKSUMS
) || fail 'Source or partial installation differs from the reviewed revision'
# Retain the original tree and use a temporary, verified two-line repair beside the original installer.
src=/opt/dawn-bootstrap/worker/fleet/install.sh
tmp=$(mktemp /opt/dawn-bootstrap/worker/fleet/.resume.XXXXXX)
trap 'rm -f -- "$tmp"' EXIT
sed -e 's|^install -m 700 bridge.py |install -m 700 worker/fleet/bridge.py |' \
    -e 's|^install -m 700 reset.sh |install -m 700 worker/fleet/reset.sh |' "$src" > "$tmp"
[[ $(sha256sum "$tmp" | cut -d' ' -f1) == 273a9845b021975c8cf5b864bbebd48303bed7ad4dc5af8388e4993ce718dccd ]] || fail 'Patched installer checksum mismatch'
bash -n "$tmp"
backup=$(mktemp -d /opt/dawn-fleet-recovery.XXXXXX)
mv -T /opt/dawn-fleet "$backup/partial"
echo "Original partial installation preserved at $backup/partial"
echo 'Resuming the reviewed fleet setup; building images may take several minutes.'
bash "$tmp" worker
systemctl is-active dawn-vault.service docker.service dawn-fleet.service dawn-orders.service
docker ps --format 'table {{.Names}}\t{{.Status}}'
echo 'Fleet setup finished. Verify the broker receipt and leave workload grants unchanged.'
