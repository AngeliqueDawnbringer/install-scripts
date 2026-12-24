#!/bin/bash
# Temporary owner-authorized private-repository light runner on the already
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
name=dawn-ci-job
if docker inspect "$name" >/dev/null 2>&1; then fail 'A managed or temporary GitHub runner already exists. Do not start a second one.'; fi
[[ ! -e /run/dawn-fleet/preparing-github ]] || fail 'Wait for the existing image preparation to finish.'
[[ $(docker network inspect -f '{{.Internal}}' dawn-ci_sandbox) == true ]] || fail 'Restricted runner network not present'
gateway=$(docker ps -q --filter label=com.docker.compose.project=dawn-ci --filter label=com.docker.compose.service=gateway)
[[ $gateway =~ ^[a-f0-9]{12,64}$ && $(docker inspect -f '{{.State.Running}}' "$gateway") == true ]] || fail 'Restricted GitHub gateway not running'
image=$(docker image inspect -f '{{.Id}}' dawn-ci-runner:2.339.1) || fail 'Pinned runner image is not prepared; no new build attempted'
[[ $image =~ ^sha256:[a-f0-9]{64}$ && $(docker image inspect -f '{{.Config.User}}' "$image") == 31001:31001 ]] || fail 'Unexpected image or user'
# Verify the existing immutable image's actual runner version before credentials.
docker run --rm --pull never --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=16m --tmpfs /runner/_diag:rw,noexec,nosuid,nodev,size=16m,uid=31001,gid=31001,mode=0700 --cap-drop ALL --security-opt no-new-privileges --entrypoint /bin/bash "$image" -c './bin/Runner.Listener --version' | grep -Fx '2.339.1' || fail 'Wrong runner executable version'
printf '\nTemporary private repository runner: AngeliqueDawnbringer/dawnbringer.net\n'
printf 'Use the one-time registration token from Settings > Actions > Runners > New self-hosted runner.\n'
printf 'Only trusted lightweight jobs; no Docker socket or host secrets. Stops after six hours.\n'
printf 'When you see Listening for Jobs, detach with Ctrl-P then Ctrl-Q. Stop early: sudo docker stop dawn-ci-job\n\n'
# The container is disposable, non-root, and shares ONLY the existing restricted
# internal egress network. No volumes are mounted from the host. A short-lived
# registration token is entered directly at the TTY and never in chat/argv on
# the host, container environment, history, or persistent secret file.
exec docker run --rm -it --pull never --name "$name" --label net.dawn.temporary=github-light \
 --network dawn-ci_sandbox --cap-drop ALL --security-opt no-new-privileges --init \
 --pids-limit 128 --memory 1024m --memory-swap 1024m --cpus 1.5 --user 31001:31001 \
 --log-driver local --log-opt max-size=2m --log-opt max-file=2 \
 -e http_proxy=http://gateway:3128 -e https_proxy=http://gateway:3128 -e no_proxy=localhost,127.0.0.1 \
 --tmpfs /tmp:rw,nosuid,nodev,size=128m \
 --tmpfs /runner/_work:rw,nosuid,nodev,size=512m,uid=31001,gid=31001,mode=0700 \
 --tmpfs /runner/_diag:rw,noexec,nosuid,nodev,size=32m,uid=31001,gid=31001,mode=0700 \
 --workdir /runner --entrypoint /bin/bash "$image" -c '
 set +x
 set -euo pipefail
 umask 077
 [[ $(id -u) == 31001 && ! -e /var/run/docker.sock ]]
 read -rsp "Paste GitHub one-time registration token (hidden): " token </dev/tty; echo
 [[ $token =~ ^[A-Za-z0-9_-]{20,300}$ ]] || { echo "Invalid registration token format"; exit 1; }
 runner_name=dawn-drone1-temp-$(date -u +%H%M%S)
 ./config.sh --url https://github.com/AngeliqueDawnbringer/dawnbringer.net --token "$token" --name "$runner_name" --labels dawn-ci-light --work _work --unattended --disableupdate
 unset token
 echo "Temporary runner registered: $runner_name"
 exec timeout --signal=TERM --kill-after=30s 6h ./run.sh
 '
