#!/usr/bin/env bash
# Usage: `. scripts/env.sh` (must be sourced, not executed).
#
# Exports every key in .env into the current shell so Ansible and the
# Makefile see identical values. Only checks that the file exists — per-key
# validation (a named, actionable error for each missing/blank var) is the
# preflight role's job once Ansible actually runs.

ENV_FILE="${ENV_FILE:-.env}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "scripts/env.sh: $ENV_FILE not found. Copy .env.example to .env and fill in real values." >&2
  return 1 2>/dev/null || exit 1
fi

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a
