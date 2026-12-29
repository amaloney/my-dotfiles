#!/usr/bin/env bash
# ExecCondition for borgmatic-nas.service: exit 0 when a backup is due, 1 to skip (not a failure).
# Usage: due.sh <max-age>   e.g. 20h, 90m — any value `date --date="-<max-age>"` understands
set -o errexit -o nounset -o pipefail

readonly STAMP_LAST_SUCCESS="/var/lib/borgmatic-nas/last-success"

main() {
    local max_age="${1:?usage: due.sh <max-age>}"
    local cutoff
    local is_due=0

    max_age="${max_age/%h/ hours}"
    max_age="${max_age/%m/ minutes}"
    cutoff=$(date --date="-${max_age}" +%s)

    if [[ -f "$STAMP_LAST_SUCCESS" ]] && (( $(stat --format=%Y "$STAMP_LAST_SUCCESS") > cutoff )); then
        echo "last successful backup is newer than $1; skipping"
        is_due=1
    fi
    exit "$is_due"
}

main "$@"
