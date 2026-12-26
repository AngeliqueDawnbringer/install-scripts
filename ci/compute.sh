#!/usr/bin/env bash
# Run from the repository root. Exit 75 means missing capacity only.
set -euo pipefail
role=installer
repo=AngeliqueDawnbringer/install-scripts
sha=$(git rev-parse --verify HEAD)
[[ $sha =~ ^([0-9a-f]{40}|[0-9a-f]{64})$ ]] || exit 2
if [[ -n $(git status --porcelain --untracked-files=normal) ]]; then
    echo 'Refusing a dirty worktree. Test a clean revision.' >&2
    exit 2
fi
printf 'repository=%s sha=%s suite=integration\n' "$repo" "$sha"
missing() {
    echo "missing=$1"
    if [[ ${GITHUB_ACTIONS:-} == true ]]; then
        echo 'Runner prerequisite missing. Check runner configuration.'
        exit 1
    fi
    case "$role" in
      installer) echo 'Public source. Retain hosted CI. No self-hosted dispatch.' ;;
      traceroute|builder) echo 'No commissioned validation runner. Hold for provisioning.' ;;
      *) echo "Review required. Drone1 request ref validate/docker/$sha" ;;
    esac
    exit 75
}
case "$role" in
  installer|traceroute|builder)
    [[ $# -gt 0 ]] || { echo 'Supply the local test command as arguments.' >&2; exit 2; }
    ;;
  *) [[ $# == 0 ]] || exit 2 ;;
esac
if [[ ${GITHUB_ACTIONS:-} == true ]]; then
    [[ $GITHUB_REPOSITORY == "$repo" && $RUNNER_NAME == "drone1-$role" &&
       $CANDIDATE == "$sha" && $GITHUB_ACTOR_ID == 7858578 ]] || exit 2
    case "$GITHUB_EVENT_NAME" in
      push) [[ $GITHUB_SHA == "$sha" && $GITHUB_REF == "refs/heads/validate/docker/$sha" ]] || exit 2 ;;
      pull_request) [[ $GITHUB_REF =~ ^refs/pull/[0-9]+/merge$ ]] || exit 2 ;;
      *) exit 2 ;;
    esac
fi
command -v docker >/dev/null || missing docker
options=$(docker info --format '{{json .SecurityOptions}}') || missing docker-engine
[[ $options == *rootless* ]] || missing rootless-docker
docker buildx version >/dev/null || missing buildx
case "$role" in
  installer|traceroute|builder) "$@" || exit 1 ;;
  *) bash ci/integration.sh "$role" "$sha" || exit 1 ;;
esac
echo "PASS $sha"
