#!/bin/bash
# Persistent interim owner-authorized private-repository light runner on the already
# prepared Drone1 ONLY. Reuses its reviewed image and restricted gateway.
# No PAT, source/DB changes, host socket, vault or worker credential mounts.
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C DOCKER_HOST=unix:///var/run/docker.sock
unset DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH COMPOSE_FILE BASH_ENV
fail(){ echo "$*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fail 'Run this with sudo on Drone1'
[[ -f /etc/dawn-worker/fingerprint && ! -L /etc/dawn-worker/fingerprint ]] || fail 'Missing Drone1 identity'
read -r fp < /etc/dawn-worker/fingerprint
[[ $fp =~ ^[a-f0-9]{64}$ && $(printf '%s' "$fp" | sha256sum | cut -d' ' -f1) == 2886c93f8c5526a90f4856c9284cf0a430d4ba26777c1f4105995bc0011aa241 ]] || fail 'This is not the reviewed Drone1. Stop.'
for service in dawn-vault.service docker.service dawn-fleet.service dawn-orders.service; do systemctl is-active --quiet "$service" || fail "Required service not active: $service"; done
fleet=/opt/dawn-fleet/worker/fleet
pin(){ [[ -f $1 && ! -L $1 && $(sha256sum "$1" | cut -d' ' -f1) == "$2" ]] || fail "Reviewed source changed: $(basename "$1")"; }
pin "$fleet/Dockerfile" 15d36ed082ffb0adac2883b39720352d70dd1618da8928f1fa41958ee2a1737e
pin "$fleet/control.py" e0f34da597d36bb70bd3601e64cadcf4096173b9158933e254eada858116c182
pin "$fleet/compose.yaml" 9c36eefb2d1992e955668d124f000007f0ba9754694c8f2cf1a9c646e18e9fb4
[[ $# -eq 1 ]] || fail 'Usage: sudo bash persistent-gh-runner.sh {dawnbringer.net|dawnbringer-api|dawnbringer-sbom}'
repo=$1
case "$repo" in
 dawnbringer.net) name=dawn-ci-job ;;
 dawnbringer-api) name=dawn-ci-job-api ;;
 dawnbringer-sbom) name=dawn-ci-job-sbom ;;
 *) fail 'Not an approved private repository' ;;
esac
exec 9>/run/lock/dawn-ci-persistent.lock
flock -n 9 || fail 'Another runner setup is in progress'
if docker inspect "$name" >/dev/null 2>&1; then
 fail "Container $name already exists. Do not replace a running job; check GitHub Runners for idle status first."
fi
count=1
for existing in dawn-ci-job dawn-ci-job-api dawn-ci-job-sbom; do
 if docker inspect "$existing" >/dev/null 2>&1; then count=$((count+1)); fi
done
# Reserve 1 GiB for the host, plus each runner's 1 GiB hard memory cap.
memory_kib=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
[[ $memory_kib =~ ^[0-9]+$ ]] || fail 'Unable to verify host memory'
(( memory_kib >= (count+1)*1024*1024-131072 )) || fail "Insufficient assigned host RAM for $count runner(s); allow memory to scale first."

[[ ! -e /run/dawn-fleet/preparing-github ]] || fail 'Wait for the existing image preparation to finish.'
[[ $(docker network inspect -f '{{.Internal}}' dawn-ci_sandbox) == true ]] || fail 'Restricted runner network not present'
gateway=$(docker ps -q --filter label=com.docker.compose.project=dawn-ci --filter label=com.docker.compose.service=gateway)
[[ $gateway =~ ^[a-f0-9]{12,64}$ && $(docker inspect -f '{{.State.Running}}' "$gateway") == true ]] || fail 'Restricted GitHub gateway not running'
image=$(docker image inspect -f '{{.Id}}' dawn-ci-runner:2.339.1) || fail 'Pinned runner image is not prepared; no new build attempted'
[[ $image =~ ^sha256:[a-f0-9]{64}$ && $(docker image inspect -f '{{.Config.User}}' "$image") == 31001:31001 ]] || fail 'Unexpected image or user'
# Verify the existing immutable image's actual runner version before credentials.
docker run --rm --pull never --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=16m --tmpfs /runner/_diag:rw,noexec,nosuid,nodev,size=16m,uid=31001,gid=31001,mode=0700 --cap-drop ALL --security-opt no-new-privileges --entrypoint /bin/bash "$image" -c './bin/Runner.Listener --version' | grep -Fx '2.339.1' || fail 'Wrong runner executable version'
printf '\nPersistent private repository runner: AngeliqueDawnbringer/%s\n' "$repo"
printf 'Create a fresh registration token at https://github.com/AngeliqueDawnbringer/%s/settings/actions/runners/new\n' "$repo"
printf 'Use trusted light jobs only. No Docker socket or host secrets.\n'
printf 'Wait for Listening for Jobs, then detach Ctrl-P followed by Ctrl-Q.\n'
# Keep each runner's config in its own container, never in the image or host environment.
# Enable restart only after successful configuration and detach.
docker create -it --pull never --restart no --name "$name" --label net.dawn.temporary=github-persistent --label "net.dawn.repo=$repo" \
 --network dawn-ci_sandbox --cap-drop ALL --security-opt no-new-privileges --init \
 --pids-limit 128 --memory 1024m --memory-swap 1024m --cpus 1.5 --user 31001:31001 \
 --log-driver local --log-opt max-size=2m --log-opt max-file=2 \
 -e http_proxy=http://gateway:3128 -e https_proxy=http://gateway:3128 -e no_proxy=localhost,127.0.0.1 \
 --tmpfs /tmp:rw,nosuid,nodev,size=128m \
 --tmpfs /runner/_work:rw,nosuid,nodev,size=512m,uid=31001,gid=31001,mode=0700 \
 --tmpfs /runner/_diag:rw,noexec,nosuid,nodev,size=32m,uid=31001,gid=31001,mode=0700 \
 -e "DAWN_REPO=$repo" --workdir /runner --entrypoint /bin/bash "$image" -c '
 set +x
 set -euo pipefail
 umask 077
 [[ $(id -u) == 31001 && ! -e /var/run/docker.sock ]]
 if [[ ! -f .dawn-configured ]]; then
   [[ ! -e .runner && ! -e .credentials ]] || { echo "Partial registration; do not overwrite existing credentials"; exit 1; }
   read -rsp "Paste GitHub one-time registration token (hidden): " token </dev/tty; echo
   [[ $token =~ ^[A-Za-z0-9_-]{20,300}$ ]] || { echo "Invalid registration token format"; exit 1; }
   runner_name=dawn-drone1-${DAWN_REPO//./-}-$(date -u +%H%M%S)
   ./config.sh --url "https://github.com/AngeliqueDawnbringer/$DAWN_REPO" --token "$token" --name "$runner_name" --labels dawn-ci-light --work _work --unattended --disableupdate
   unset token
   [[ -s .runner && -s .credentials ]] || { echo "Registration state incomplete"; exit 1; }
   touch .dawn-configured
   echo "Registered persistent runner: $runner_name"
 fi
 [[ -s .runner && -s .credentials ]] || { echo "Registration state missing"; exit 1; }
 exec ./run.sh
 '
docker start -ai "$name" || true
# The owner detaches after the listener is online. Enable restart only for that
# successfully configured, currently running container. Do not restart failures.
[[ $(docker inspect -f '{{.State.Running}}' "$name") == true ]] || fail "Setup did not leave $name running; inspect the exact output before retrying."
docker exec --user 31001:31001 "$name" /bin/bash -c 'test -f /runner/.dawn-configured && test -s /runner/.runner && test -s /runner/.credentials' || fail 'Registration not verified; restart remains disabled.'
docker update --restart unless-stopped "$name" >/dev/null
printf 'Persistent runner enabled: %s\n' "$name"
docker ps --filter "name=^/${name}$" --format '{{.Names}} {{.Status}}'
