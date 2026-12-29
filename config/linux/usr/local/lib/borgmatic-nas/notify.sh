#!/usr/bin/env bash
# Desktop notification from the root backup service to whoever owns the active seat0 session.
# Called by borgmatic command hooks. Usage: notify.sh <start|finish|fail>
# Never fails the backup: no session, no bus, or no notify-send all just exit 0.
set -o nounset -o pipefail

readonly APP_NAME="Backup"

main() {
    local event="${1:-}"
    local session user uid summary body icon urgency

    case "$event" in
        start)  summary="Backup started";  body="Backing up to the NAS…";         icon="drive-harddisk";  urgency="low" ;;
        finish) summary="Backup finished"; body="All files are backed up.";       icon="emblem-ok";       urgency="normal" ;;
        fail)   summary="Backup failed";   body="See: journalctl -u borgmatic-nas"; icon="dialog-error";  urgency="critical" ;;
        *) echo "usage: notify.sh <start|finish|fail>" >&2; exit 0 ;;
    esac

    session=$(loginctl show-seat seat0 --property=ActiveSession --value 2>/dev/null)
    if [[ -n "$session" ]]; then
        user=$(loginctl show-session "$session" --property=Name --value 2>/dev/null)
        uid=$(loginctl show-session "$session" --property=User --value 2>/dev/null)
    fi

    if [[ -n "${user:-}" && -S "/run/user/${uid:-}/bus" ]] && command -v notify-send &>/dev/null; then
        runuser --user "$user" -- env DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" \
            notify-send --app-name="$APP_NAME" --icon="$icon" --urgency="$urgency" "$summary" "$body" || true
    fi
    exit 0
}

main "$@"
