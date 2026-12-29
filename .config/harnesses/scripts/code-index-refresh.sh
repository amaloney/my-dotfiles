#!/usr/bin/env bash
# Hook wrapper for `code-index refresh`: exits in milliseconds when nothing is due, because the command itself takes
# seconds to start and one of the hooks runs after every edit.
# Usage: code-index-refresh.sh [path]   (default: cwd; any path inside the repo resolves to its top level)
set -o errexit -o nounset -o pipefail

readonly WEEK_MINUTES=10080 # STALE_AFTER_SECONDS in code_index.refresh
readonly RETRY_MINUTES=10

repo=$(git -C "${1:-.}" rev-parse --show-toplevel 2>/dev/null) || exit 0
graph="$repo/.harness/code-index/code_graph.db"
attempt="$repo/.harness/.code-index-refresh"

modified_within() {
    [[ -n $(find "$1" -mmin "-$2" 2>/dev/null) ]]
}

if modified_within "$graph" "$WEEK_MINUTES" || modified_within "$attempt" "$RETRY_MINUTES"; then
    exit 0
fi
mkdir -p "$repo/.harness"
touch "$attempt"

# The package is installed in the dotfiles environment only, so other repos use it from there, not through crun
dotfiles=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../../.." && pwd)
command="$dotfiles/.conda/dev/bin/code-index"
if [[ ! -x "$command" ]]; then
    echo "harness: code-index is not installed, index skipped; run: make -C $dotfiles code-index-package"
    exit 0
fi
"$command" refresh --repo "$repo" || echo "harness: code-index refresh failed for $repo"
