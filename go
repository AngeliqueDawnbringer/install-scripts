#!/bin/bash
dawn_lifecycle() (
  set -euo pipefail
  umask 077
  stage=$(mktemp -d)
  trap 'rm -rf -- "$stage"' EXIT
  cd "$stage"
  url=https://raw.githubusercontent.com/AngeliqueDawnbringer/install-scripts/a52364233bed09b094f553f57fbcfda427468368fb46940aa66566e3e819870a/lifecycle
  pids=()
  for f in SHA256SUMS install host.py db.py web.py roll.py; do
    curl -qfsSL --proto '=https' --proto-redir '=https' --max-time 60 --retry 2 -o "$f" "$url/$f" &
    pids+=("$!")
  done
  for p in "${pids[@]}"; do wait "$p"; done
  echo 'e89fddaf661f5650bf0c98a4ca8d458b3972f7234e4faf46233ba2a271662501  SHA256SUMS' | sha256sum -c -
  sha256sum --strict -c SHA256SUMS
  sudo /bin/bash -s -- "$stage" <<'ROOT'
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
for file in SHA256SUMS install host.py db.py web.py roll.py; do
  cp --no-dereference -- "$1/$file" "$file"
  [[ -f $file && ! -L $file ]]
done
echo 'e89fddaf661f5650bf0c98a4ca8d458b3972f7234e4faf46233ba2a271662501  SHA256SUMS' | sha256sum -c -
sha256sum --strict -c SHA256SUMS
/bin/bash "$work/install"
ROOT
)
dawn_lifecycle
