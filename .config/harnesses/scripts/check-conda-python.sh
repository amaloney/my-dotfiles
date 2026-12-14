#!/usr/bin/env bash
# PreToolUse hook: block if Python is system Python (not conda-managed).
# Exit 0 = allow, Exit 2 = block

set -euo pipefail

# Check if command contains python
cmd=$(jq -r '.tool_input.command // empty' 2>/dev/null || echo "")
if [[ -z "$cmd" ]]; then
    exit 0
fi

readonly PYTHON_WORD='(^|[[:space:]/])python[0-9.]*([[:space:]]|$)'

# crun runs its arguments in conda, so `crun python …` is the sanctioned route; strip those so only a bare python
# elsewhere in the command (e.g. `crun ls; python x.py`) still gets checked.
unwrapped=$(echo "$cmd" | sed -E 's#(^|[[:space:];&|(])([^[:space:];&|()]*/)?crun[[:space:]]+([^[:space:];&|()]*/)?python[0-9.]*([[:space:]]|$)#\1crun-python\4#g')

if ! echo "$unwrapped" | grep -qE "$PYTHON_WORD"; then
    exit 0
fi

# Find which python would be used
python_path=$(which python3 2>/dev/null || which python 2>/dev/null || echo "")
if [[ -z "$python_path" ]]; then
    echo "No python found on PATH" >&2
    exit 2
fi

# Resolve symlinks
real_python=$(realpath "$python_path" 2>/dev/null || readlink -f "$python_path" 2>/dev/null || echo "$python_path")

# Installers name their prefix with a version suffix (miniconda3, miniforge3, anaconda3).
if [[ "$real_python" == *"/conda/"* ]] || \
   [[ "$real_python" == *"/miniforge"*"/"* ]] || \
   [[ "$real_python" == *"/anaconda"*"/"* ]] || \
   [[ "$real_python" == *"/miniconda"*"/"* ]] || \
   [[ "$real_python" == *"/.conda/"* ]]; then
    exit 0
fi

# Check CONDA_PREFIX (indicates active conda env)
if [[ -n "${CONDA_PREFIX:-}" ]]; then
    exit 0
fi

# System Python detected
echo "BLOCKED: System Python detected at $real_python" >&2
echo "Run it through crun: ~/.config/harnesses/scripts/crun python <args> (or the repo's scripts/crun)." >&2
exit 2
