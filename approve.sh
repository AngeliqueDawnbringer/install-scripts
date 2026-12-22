#!/bin/bash
# Interactive worker review on the managed Debian host. The HTTPS reviewer
# performs authentication, validates the decision and records the audit event.
set +x
set -euo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
die() { echo "$*" >&2; exit 1; }
(( EUID == 0 )) || die 'Run with sudo bash approve.sh'
[[ -t 0 ]] || die 'Interactive terminal required'
cd /var/lib/dawn-api
shopt -s nullglob
pending=()
for file in requests/*; do
    fp=${file##*/}
    [[ $fp =~ ^[0-9a-f]{64}$ && -f $file && ! -L $file ]] || continue
    if [[ -e decisions/$fp ]]; then
        echo "Already reviewed: $fp"
        continue
    fi
    pending+=("$fp")
    printf '%d. dawn-%s\n   SHA256 %s\n' "${#pending[@]}" "${fp:0:16}" "$fp"
done
(( ${#pending[@]} > 0 )) || die 'No pending requests. No changes made.'
read -rp 'Request number (Enter cancels): ' number
[[ $number =~ ^[1-9][0-9]{0,3}$ ]] && (( number <= ${#pending[@]} )) || die 'Cancelled'
fp=${pending[number-1]}
printf 'Compare the entire SHA256 value with the worker console:\n%s\n' "$fp"
echo 'Approval grants queue access and automatic certificate renewal.'
read -rp 'If it matches, type APPROVE to continue: ' choice
[[ $choice == APPROVE ]] || die 'Cancelled'
[[ ! -e decisions/$fp ]] || die 'Request already reviewed'
# Let curl prompt for the password. Never pass it in arguments or follow redirects.
reply=$(curl -qfsS --noproxy '*' --max-time 30 --resolve api.dawnbringer.net:443:127.0.0.1 \
    -u admin -H 'Origin: https://api.dawnbringer.net' \
    --data "fingerprint=$fp&decision=approve" "https://api.dawnbringer.net/v1/worker-review/$fp") || die 'Review failed. Check HTTPS and admin authentication.'
[[ $reply == "Recorded approve for $fp" ]] || die 'No approval confirmation. Check the review page.'
echo "$reply"
for ((i=0;i<80;i++)); do
    if [[ -s issued/$fp ]]; then
        echo 'Certificate issued. On the Ubuntu worker run sudo systemctl start dawn-worker-enroll.service'
        exit 0
    fi
    sleep 1
done
echo 'Approval recorded. Issuance still pending. Refresh enrollment on Ubuntu and check the issuer logs.'
