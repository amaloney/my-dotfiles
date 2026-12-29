#!/usr/bin/env bash
# ExecStart for borgmatic-nas.service: run borgmatic and publish progress to a status file
# (/run/borgmatic-nas/status.json) for a top-bar indicator to read.
# Non-progress output passes through to stdout, so it still lands in `journalctl -u borgmatic-nas`.
set -o errexit -o nounset -o pipefail

readonly DIR_RUNTIME="/run/borgmatic-nas"
readonly DIR_STATE="/var/lib/borgmatic-nas"
readonly PATH_STATUS="$DIR_RUNTIME/status.json"
readonly STAMP_LAST_SUCCESS="$DIR_STATE/last-success"
# Previous archive's original size; borg can't know the total up front, so percent is estimated from it
readonly PATH_LAST_SIZE="$DIR_STATE/last-size"

write_status() {
    local state="$1" bytes="${2:-0}" files="${3:-0}" path="${4:-}"
    local estimate=0 temp
    [[ -f "$PATH_LAST_SIZE" ]] && estimate=$(<"$PATH_LAST_SIZE")
    temp=$(mktemp "$DIR_RUNTIME/.status.XXXXXX")
    jq --null-input \
        --arg state "$state" --arg path "$path" --arg updated "$(date --iso-8601=seconds)" \
        --argjson bytes "$bytes" --argjson files "$files" --argjson estimate "$estimate" \
        '{state: $state, bytes: $bytes, files: $files, path: $path, updated: $updated,
          percent: (if $state == "finished" then 100
                    elif $state == "running" and $estimate > 0 then ([($bytes * 100 / $estimate | floor), 99] | min)
                    else null end)}' \
        >"$temp"
    chmod 644 "$temp"
    mv "$temp" "$PATH_STATUS"
}

# Reads borgmatic --log-json lines. Borg's progress records may arrive bare or wrapped in a borgmatic log
# record's "message" field; both are handled. Everything else is echoed for the journal.
publish_progress() {
    local line progress bytes=0 files=0 path=""
    while IFS= read -r line; do
        # "running<TAB>bytes<TAB>files<TAB>path" for progress, "finished" for borg's end marker, empty otherwise
        progress=$(jq --raw-output '
            (if type == "object" and .type == "archive_progress" then .
             elif type == "object" and (.message | type) == "string" then (.message | fromjson? // empty)
             else empty end)
            | select(.type? == "archive_progress")
            | if .finished then "finished"
              else ["running", .original_size // 0, .nfiles // 0, .path // ""] | @tsv end' <<<"$line" 2>/dev/null \
            || true)
        case "$progress" in
            running*)
                IFS=$'\t' read -r _ bytes files path <<<"$progress"
                write_status running "$bytes" "$files" "$path"
                ;;
            finished) ;;
            *) echo "$line" ;;
        esac
    done
    echo "$bytes $files" >"$DIR_RUNTIME/.totals"
}

main() {
    local borgmatic_status bytes files

    mkdir --parents "$DIR_RUNTIME" "$DIR_STATE"
    write_status running

    set +o errexit
    borgmatic --log-json --verbosity 0 create --progress prune compact check 2>&1 | publish_progress
    borgmatic_status=${PIPESTATUS[0]}
    set -o errexit

    read -r bytes files <"$DIR_RUNTIME/.totals"
    rm --force "$DIR_RUNTIME/.totals"
    if (( borgmatic_status == 0 )); then
        touch "$STAMP_LAST_SUCCESS"
        if (( bytes > 0 )); then
            echo "$bytes" >"$PATH_LAST_SIZE"
        fi
        write_status finished "$bytes" "$files"
    else
        write_status failed "$bytes" "$files"
    fi
    exit "$borgmatic_status"
}

main "$@"
