#!/bin/sh
# Public vendor archive download ONLY. No host identities, credentials,
# deployment, installation, image loading, scanner execution, or privileges.
set -eu
umask 077
[ "$(id -u)" -ne 0 ] || { echo 'HOLD: run as ordinary user, not sudo'; exit 1; }
name=grype-p0.tar.zst
size=242112372
sha=201570a2b35b41bea692b4e9aa0a059a1c0dc154f2cc0e4448985db0d04fe11f
url='https://grype.anchore.io/databases/v6/vulnerability-db_v6.1.11_2026-12-23T00:18:54Z_1798093378.tar.zst?checksum=sha256%3A201570a2b35b41bea692b4e9aa0a059a1c0dc154f2cc0e4448985db0d04fe11f'
verify() {
 [ -f "$1" ] && [ ! -L "$1" ] && [ "$(stat -c '%s' -- "$1")" = "$size" ] && [ "$(sha256sum -- "$1" | cut -d ' ' -f1)" = "$sha" ]
}
if [ -e "$name" ] || [ -L "$name" ]; then
 verify "$name" || { echo 'HOLD: existing archive differs; no overwrite'; exit 1; }
else
 t=$(mktemp './.grype-p0-fetch.XXXXXXXX')
 trap 'rm -f -- "$t"' EXIT HUP INT TERM
 curl -q --fail --silent --show-error --location --max-redirs 3 --connect-timeout 15 --max-time 900 --max-filesize "$size" --proto '=https' --proto-redir '=https' -o "$t" "$url"
 verify "$t" || { echo 'HOLD: archive size or SHA256 mismatch'; exit 1; }
 ln -- "$t" "$name" || { echo 'HOLD: destination appeared; no overwrite'; exit 1; }
 rm -- "$t"
 trap - EXIT HUP INT TERM
fi
printf '%s\n' 'VERIFIED OFFICIAL GRYPE ARCHIVE ONLY; NOT IMPORTED; NO BUILD OR DEPLOYMENT' "$name SHA256 $sha"
