#!/usr/bin/env bash
# Adds sandbox write folders and network hosts to one Claude Code settings file.
# Usage: sandbox-allow-write.sh [--scope local|project|user] [--write DIR]... [--domain HOST]...
#   local   (default) ./.claude/settings.local.json: this repo, only you, not committed
#   project ./.claude/settings.json: this repo, everyone who clones it
#   user    ~/.claude/settings.json: every repo
# With no --write and no --domain, adds the current folder.
set -o errexit -o nounset -o pipefail

scope="local"
write_dirs=()
domains=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --scope) scope="$2"; shift 2 ;;
        --write) write_dirs+=("$2"); shift 2 ;;
        --domain) domains+=("$2"); shift 2 ;;
        -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
        *) echo "Unknown option: $1 (see --help)" >&2; exit 1 ;;
    esac
done

case "$scope" in
    local) settings="$PWD/.claude/settings.local.json" ;;
    project) settings="$PWD/.claude/settings.json" ;;
    user) settings="$HOME/.claude/settings.json" ;;
    *) echo "Unknown scope: $scope (use local, project or user)" >&2; exit 1 ;;
esac

command -v jq &>/dev/null || { echo "jq is not installed; install it and run this again." >&2; exit 1; }

[[ ${#write_dirs[@]} -eq 0 && ${#domains[@]} -eq 0 ]] && write_dirs=("$PWD")

# The sandbox resolves symlinks, so store the physical path it will compare against.
resolved_dirs=()
for dir in "${write_dirs[@]}"; do
    [[ -d "$dir" ]] || { echo "Folder not found: $dir (create it first, then run this again)." >&2; exit 1; }
    resolved_dirs+=("$(cd "$dir" && pwd -P)")
done

mkdir -p "$(dirname "$settings")"
[[ -s "$settings" ]] || echo '{}' > "$settings"
jq empty "$settings" 2>/dev/null || { echo "Not valid JSON, left unchanged: $settings" >&2; exit 1; }

backup="$settings.bak.$(date +%Y%m%d-%H%M%S)"
cp "$settings" "$backup"

temp=$(mktemp)
trap 'rm -f "$temp"' EXIT
# jq consumes a literal "--", so folders and hosts are split by a marker no path or host can equal.
jq --indent 2 '
    ($ARGS.positional | index("::hosts::")) as $split
    | ($ARGS.positional[:$split]) as $dirs
    | ($ARGS.positional[$split + 1:]) as $hosts
    | .sandbox.filesystem.allowWrite = ((.sandbox.filesystem.allowWrite // []) + $dirs | unique)
    | .sandbox.network.allowedDomains = ((.sandbox.network.allowedDomains // []) + $hosts | unique)
    | if (.sandbox.network.allowedDomains | length) == 0 then del(.sandbox.network.allowedDomains) else . end
    | if (.sandbox.network // {}) == {} then del(.sandbox.network) else . end
    ' "$settings" --args "${resolved_dirs[@]}" "::hosts::" "${domains[@]}" > "$temp"

# Write through the file instead of replacing it, so a symlinked settings file stays a symlink.
cat "$temp" > "$settings"

echo "Updated $settings"
jq '.sandbox' "$settings"
echo "Backup of the previous file: $backup"

if [[ "$scope" == "local" ]] && git rev-parse --is-inside-work-tree &>/dev/null \
    && ! git check-ignore --quiet "$settings"; then
    echo "Warning: git does not ignore $settings; add .claude/settings.local.json to .gitignore." >&2
fi

echo "Restart Claude Code, then check the result under /sandbox."
