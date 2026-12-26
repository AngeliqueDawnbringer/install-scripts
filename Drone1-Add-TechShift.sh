#!/bin/bash
# Add one persistent repository runner, using the existing Drone1 image and engine.
set +x
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH COMPOSE_PROJECT_NAME COMPOSE_FILE
fail(){ echo "$*" >&2; exit 1; }
[[ $EUID == 0 && $(hostname -s) == drone1 ]] || fail 'Run via sudo on drone1 only'
cd /srv/github-runner-web
d(){ docker --host unix:///var/run/docker.sock "$@"; }
name=drone1-techshiftab
url=https://github.com/AngeliqueDawnbringer/techshiftab
dir=/srv/github-runner-techshiftab
file=$dir/compose.yaml
engine=/srv/dawn-image-build/socket
dc(){ d compose --project-name drone1-techshiftab --env-file /dev/null -f "$file" "$@"; }
verify(){
  [[ $(dc ps -q runner) == "$(d inspect -f '{{.Id}}' "$name")" ]] || fail 'Unexpected container'
  d exec "$name" sh -ec 'test -s /home/runner/.runner; test -s /home/runner/.credentials; docker buildx version'
  d exec "$name" docker info --format '{{json .SecurityOptions}}' | grep -q rootless || fail 'Engine is not rootless'
  d exec -i "$name" docker build --network none -t dawn-test/techshiftab:local - <<'BUILD'
FROM scratch
LABEL test="techshiftab"
BUILD
  d inspect -f 'Runner {{.Name}} running={{.State.Running}} memory={{.HostConfig.Memory}}' "$name"
  echo "Local checks passed. Check for Idle at $url/settings/actions/runners"
}
case ${1:-} in
  verify) verify; exit ;;
  check|add) ;;
  *) fail 'Use check, add or verify' ;;
esac
[[ -S $engine/docker.sock && $(stat -c %u "$engine/docker.sock") == "$(id -u dawn-image-build)" ]] || fail 'Shared rootless socket missing or changed'
gid=$(id -g dawn-image-build)
[[ $(stat -c %g "$engine/docker.sock") == "$gid" ]] || fail 'Socket group changed'
ref=drone1-web
[[ $(d compose ps -q runner) == "$(d inspect -f '{{.Id}}' "$ref")" ]] || fail 'Existing web runner did not match Compose'
d exec "$ref" docker info --format '{{json .SecurityOptions}}' | grep -q rootless || fail 'Shared builder is not rootless'
img=$(d inspect -f '{{.Image}}' "$ref")
[[ $img =~ ^sha256:[a-f0-9]{64}$ ]] || fail 'Unexpected runner image'
owner=$(d exec "$ref" stat -c '%u:%g' /home/runner/.runner)
[[ $owner =~ ^[1-9][0-9]*:[0-9]+$ ]] || fail 'Expected unprivileged runner'
work=$(d exec "$ref" sh -ec 'cd /home/runner; test -x ./config.sh && test -x ./run.sh && pwd') || fail 'Expected runner programs in /home/runner. Stop for layout review.'
[[ $work == /home/runner ]] || fail 'Unexpected layout'
if d container inspect "$name" >/dev/null 2>&1 || d volume inspect "$name-home" >/dev/null 2>&1 || [[ -e $dir ]]; then
  fail 'Existing TechShift setup detected. Do not register twice. Inspect the container and use verify.'
fi
# Check the pristine image, never copy a runner home or credentials from another repo.
d run --rm --pull never --network none --user "$owner" --group-add "$gid" \
  -v "$engine:/run/dawn-engine:ro" -e DOCKER_HOST=unix:///run/dawn-engine/docker.sock \
  --entrypoint /bin/bash "$img" -ec '
    cd /home/runner
    test -x ./config.sh && test -x ./run.sh && test -w . || exit 1
    test ! -e .runner && test ! -e .credentials || exit 1
    docker buildx version
    docker info --format "{{json .SecurityOptions}}" | grep -q rootless
  ' || fail 'Image, account or socket preflight failed. Existing services unchanged.'
echo 'PASS existing runner image and shared rootless engine'
[[ $1 == add ]] || exit 0
echo "Paste only the temporary registration token for $url" >&2
IFS= read -rs token || fail 'Missing registration token'
echo >&2
[[ $token =~ ^[A-Za-z0-9_.-]+$ ]] || fail 'Invalid token format'
install -d -m 700 "$dir"
cat > "$file" <<YAML
services:
  runner:
    image: "$img"
    pull_policy: never
    container_name: $name
    user: "$owner"
    working_dir: /home/runner
    group_add: ["$gid"]
    mem_limit: 4g
    restart: unless-stopped
    init: true
    security_opt: ["no-new-privileges:true"]
    cap_drop: [ALL]
    environment:
      HOME: /home/runner
      DOCKER_HOST: unix:///run/dawn-engine/docker.sock
    entrypoint: ["/bin/bash","./run.sh"]
    volumes:
      - home:/home/runner
      - $engine:/run/dawn-engine:ro
volumes:
  home:
    name: $name-home
YAML
dc config -q
printf '%s\n' "$token" | dc run --rm -T --no-deps --entrypoint /bin/bash runner -ec '
  set +x
  test ! -e .runner && test ! -e .credentials || exit 1
  IFS= read -r ACTIONS_RUNNER_INPUT_TOKEN
  export ACTIONS_RUNNER_INPUT_TOKEN
  exec ./config.sh --unattended --url https://github.com/AngeliqueDawnbringer/techshiftab --name drone1-techshiftab --labels dawn-techshiftab --work _work
'
unset token
dc up -d --no-deps --pull never runner
verify
