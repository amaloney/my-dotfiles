# Claude Code telemetry and privacy environment variables.
#
# Usage:
#   sourced automatically by ~/.bashrc (from the directory the .bashrc symlink points into)
#
# Source of truth (the full list of variables, a few hundred of them):
#   https://code.claude.com/docs/en/env-vars
#   https://code.claude.com/docs/en/settings-reference   (the settings.json `env` block)
#
# The list below was taken from the docs on 2026-11-13.
#
# Ways to set these:
#   1. Shell: source this file (from ~/.bashrc or by hand). Claude Code inherits the
#      shell environment.
#   2. Settings: the "env" block of a Claude Code settings file. JSON has no comments, which
#      is why the explanations live here.
#        ~/.claude/settings.json            every project (user scope)
#        <repo>/.claude/settings.json       committed, shared with the team
#        <repo>/.claude/settings.local.json this repo only, not committed
#      Some variables (CLAUDE_CODE_OAUTH_TOKEN, OTEL_LOG_USER_PROMPTS, ...) are ignored in
#      project and local settings files. Set those in the shell or in ~/.claude/settings.json.
#
# Values: unless noted, DISABLE_* variables count as "on" for ANY non-empty value, so
# DISABLE_TELEMETRY=0 still disables telemetry. To turn one back off, unset it
# (`unset DISABLE_TELEMETRY`); don't set it to 0.

# ----------------------------------------------------------------------------------------------------------------------
# Usage analytics and error reporting (active)
# ----------------------------------------------------------------------------------------------------------------------
export DISABLE_TELEMETRY=1
export DISABLE_ERROR_REPORTING=1
export DO_NOT_TRACK=1
export CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY=1

# ----------------------------------------------------------------------------------------------------------------------
# Broader network lockdown (off by default; read before enabling)
# ----------------------------------------------------------------------------------------------------------------------
# NOTE: the strongest switch. Any non-empty value blocks all non-essential network traffic:
#       telemetry, error reporting, feature flags, and also AUTO-UPDATES and /bug reports.
#       With it set you have to update Claude Code by hand (`claude update`).

#export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1

# Stop fetching feature flags. DISABLE_TELEMETRY and DO_NOT_TRACK already cover this; it's
# listed for completeness. Some new features may stay off without the flags.
#export CLAUDE_CODE_DISABLE_FEATURE_FLAGS=1

# Set to `false` to stop fetching the MCP servers (connectors) configured on your claude.ai
# account.
# NOTE: use this if you don't want claude.ai connectors (Drive, Docs, etc.) loading into
#       local sessions.

#export ENABLE_CLAUDEAI_MCP_SERVERS=false

# ----------------------------------------------------------------------------------------------------------------------
# Feedback
# ----------------------------------------------------------------------------------------------------------------------
# `1` turns off /feedback, /bug and /share, and stops Claude drafting feedback reports.
export DISABLE_FEEDBACK_COMMAND=1

# `0` turns off Claude-drafted feedback for a session.
# `1` turns it on where the account has access.
export CLAUDE_CODE_SEND_FEEDBACK=0

# Send quality surveys to your own OpenTelemetry collector when non-essential traffic is
# blocked. Only useful together with CLAUDE_CODE_ENABLE_TELEMETRY.
#export CLAUDE_CODE_ENABLE_FEEDBACK_SURVEY_FOR_OTEL=1

# ----------------------------------------------------------------------------------------------------------------------
# Local data on this machine
# ----------------------------------------------------------------------------------------------------------------------
# `1` stops writing prompt history and session transcripts to disk (~/.claude/projects/...).
# NOTE: privacy win for sensitive work, but `claude --resume`, `--continue` and the up-arrow
#       prompt history will have nothing to work with.

#export CLAUDE_CODE_SKIP_PROMPT_HISTORY=1

# Keep transcripts even for nested sessions (the opposite of the setting above).
#export CLAUDE_CODE_FORCE_SESSION_PERSISTENCE=1

# Demo mode: hides your email and organization in the UI and skips onboarding. Handy when
# screen-sharing or recording.
# NOTE: set this before streaming or recording a session so account details aren't shown.

#export IS_DEMO=1

# ----------------------------------------------------------------------------------------------------------------------
# Credential protection for subprocesses (security)
# ----------------------------------------------------------------------------------------------------------------------
# `1` strips credentials (API keys, tokens) from the environment that Bash commands, hooks and
#     stdio MCP servers inherit from Claude Code.
# NOTE: important security setting. It means a command or hook Claude runs can't read your
#       ANTHROPIC_API_KEY and similar variables from its environment. It can break tools that
#       need a token from the environment (e.g. `gh` with GH_TOKEN, cloud CLIs), so test
#       your usual workflow after enabling it.
export CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1

# Used with the scrub above: a JSON object capping how many times matching scripts may run
# per session. See the docs for the exact format.
#export CLAUDE_CODE_SCRIPT_CAPS='{}'

# ----------------------------------------------------------------------------------------------------------------------
# OpenTelemetry (YOUR OWN monitoring, not the vendor's telemetry)
# ----------------------------------------------------------------------------------------------------------------------
# These send metrics and events to a collector you run. They are off unless set.
# NOTE: leave the OTEL_LOG_* content switches UNSET unless you control the collector. They
#       export prompt text, model responses, tool inputs and outputs, and raw API bodies.
# export CLAUDE_CODE_ENABLE_TELEMETRY=1
# export OTEL_LOG_USER_PROMPTS=1           # user prompt text (redacted by default)
# export OTEL_LOG_ASSISTANT_RESPONSES=1    # model response text
# export OTEL_LOG_TOOL_DETAILS=1           # tool inputs, MCP server names, raw tool errors
# export OTEL_LOG_TOOL_CONTENT=1           # tool output content
# export OTEL_LOG_RAW_API_BODIES=1         # full API request/response JSON (`1` or `file:<dir>`)
# export OTEL_METRICS_INCLUDE_ACCOUNT_UUID=false   # included by default; `false` removes it
# export OTEL_METRICS_INCLUDE_SESSION_ID=false     # included by default; `false` removes it

# ----------------------------------------------------------------------------------------------------------------------
# Miscellaneous (listed with the privacy variables in the docs)
# ----------------------------------------------------------------------------------------------------------------------
# `1` turns off installation warnings.
# export DISABLE_INSTALLATION_CHECKS=1

# `1` stops sending the interleaved-thinking beta header.
# export DISABLE_INTERLEAVED_THINKING=1

# How long (ms) `claude mcp add/remove` waits for the ~/.claude.json lock.
# export CLAUDE_CODE_CONFIG_LOCK_WAIT_MS=5000
