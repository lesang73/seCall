#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PORT="${SECALL_SERVE_PORT:-28123}"

cd "$PROJECT_ROOT"
exec "$PROJECT_ROOT/target/release/secall" serve --port "$PORT"
