#!/usr/bin/env bash
# Bootstrap or refresh a repo's .harness/code-index.
# Tri-state: missing -> install; stale (>7 days) -> rebuild; current -> exit.
# Debounced: skips if a build ran in the last 10 minutes.
# Usage: harness-refresh.sh [path]   (default: cwd; any path inside the repo resolves to its top level)
set -o errexit -o nounset -o pipefail

# Not a git repo -> nothing to do. Hooks fire from whatever cwd the shell is in, so a subdirectory must map to the
# repo root — otherwise every subdir gets its own stray .harness/
ROOT=$(git -C "${1:-.}" rev-parse --show-toplevel 2>/dev/null) || exit 0
IDX="$ROOT/.harness/code-index"
LEGACY_IDX="$ROOT/.harness/code_index"
SCRIPTS="$HOME/.config/harnesses/skills/code-index/scripts"
STAMP="$IDX/.last_build"
DEBOUNCE=600

# Pre-rename layout: fresh scripts, but keep the graph (fix-attempt history) and the user's patterns. The old
# chroma_db is dropped; vectors now live on the shared Chroma server and are rebuilt there.
if [[ -d "$LEGACY_IDX" && ! -e "$IDX" ]]; then
    echo "harness: migrating .harness/code_index -> .harness/code-index"
    "$SCRIPTS/install.sh" "$ROOT" >/dev/null
    for keeper in code_graph.db index_config.json; do
        if [[ -f "$LEGACY_IDX/$keeper" ]]; then
            mv "$LEGACY_IDX/$keeper" "$IDX/$keeper"
        fi
    done
    rm -rf "$LEGACY_IDX"
    migrated=1
elif [[ -d "$LEGACY_IDX" ]]; then
    echo "harness: both .harness/code_index and .harness/code-index exist — delete the old one"
fi

now=$(date +%s)
if [[ -f "$STAMP" ]] && (( now - $(cat "$STAMP") < DEBOUNCE )); then
    exit 0
fi

if [[ -n "${migrated:-}" ]]; then
    echo "harness: rebuilding migrated index"
elif [[ ! -d "$IDX" ]]; then
    echo "harness: bootstrapping .harness/code-index in $ROOT"
    "$SCRIPTS/install.sh" "$ROOT" >/dev/null
elif [[ ! -f "$IDX/code_graph.db" ]]; then
    echo "harness: index never built, building"
elif find "$IDX" -name "code_graph.db" -mtime +7 2>/dev/null | grep -q .; then
    echo "harness: index stale, rebuilding"
else
    exit 0
fi

# The shared Chroma and embedding services hold the vectors and the model; without both a build would fail on every
# hook. Ports come from the same env file docker compose reads; a same-named environment variable wins, as in Python.
SERVICES_ENV="$HOME/.config/harnesses/services/code-index/embedding.env"
service_port() {
    local key=$1
    if [[ -n "${!key:-}" ]]; then
        echo "${!key}"
    else
        sed -n "s/^${key}=//p" "$SERVICES_ENV" 2>/dev/null | tail -n 1
    fi
}
CHROMA_PORT=$(service_port CHROMA_PORT)
EMBED_PORT=$(service_port EMBED_PORT)
if ! curl -fsS --max-time 2 "http://127.0.0.1:${CHROMA_PORT}/api/v2/heartbeat" &>/dev/null \
    || ! curl -fsS --max-time 2 "http://127.0.0.1:${EMBED_PORT}/health" &>/dev/null; then
    echo "harness: code-index services not answering — index skipped (make code-index-up; make code-index-status)"
    exit 0
fi

# Prefer the repo's conda env interpreter (called directly: no solve/install at startup),
# then fall back to system python3.
PYTHON=""
for candidate in "$ROOT/.conda/dev/bin/python" python3; do
    if "$candidate" -c "import chromadb, httpx" &>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done

if [[ -n "$PYTHON" ]]; then
    (cd "$IDX" && "$PYTHON" build_index_temporal.py >/dev/null 2>&1) || echo "harness: index build failed"
    date +%s > "$STAMP"
else
    echo "harness: chromadb-client missing — index skipped (add conda-pypi::chromadb-client to environment.yaml)"
fi
