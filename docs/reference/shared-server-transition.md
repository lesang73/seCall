---
type: reference
status: in_progress
updated_at: 2026-09-03
canonical: true
---

# Shared seCall Server Transition

## Current transition

The shared server is a user LaunchAgent named `com.lesang.secall.shared-server`.
It runs the release binary from this worktree on `127.0.0.1:28123` with ORT
lazy loading and an ORT session pool size of one. The REST MCP adapter is a
stdio process started by a client session and forwards the five read/search MCP
tools to that loopback API.

Only the reviewer Luna launcher is currently opted in. Its next natural
restart uses the adapter; the other active sessions keep their existing stdio
`secall mcp` process. No active session is restarted as part of this change.

## Health check

```bash
launchctl print gui/$(id -u)/com.lesang.secall.shared-server
curl --fail --silent --show-error http://127.0.0.1:28123/api/status
lsof -nP -iTCP:28123 -sTCP:LISTEN
```

The expected status response contains `version`, `sessions`, `turns`, and
`vectors`. A healthy launchd job reports `state = running`, a PID, and the
loopback listener. Adapter smoke checks use `tools/list`, `status`, `recall`
with one keyword query, and `get`; these calls do not mutate the database.

## Immediate rollback

1. Stop the shared server without touching any session process:

   ```bash
   launchctl bootout gui/$(id -u)/com.lesang.secall.shared-server
   ```

2. In `/Users/mflag/.claude/bots/start-luna-engine.sh`, remove the reviewer
   adapter branch or set the reviewer MCP command back to
   `/Users/mflag/.local/bin/secall` with `args = ["mcp"]`.

3. Let the affected session reach its normal restart point. For an immediate
   client recovery, stop only that session's adapter and start the existing
   stdio MCP command from the saved launcher configuration. Do not restart the
   remaining sessions as a batch.

4. Confirm that the LaunchAgent is unloaded, port `28123` is free, and the
   existing stdio process is healthy before declaring rollback complete.

Re-loading the LaunchAgent is the forward recovery path:

```bash
launchctl bootstrap gui/$(id -u) /Users/mflag/secall-track-b-ort-threads/launchd/com.lesang.secall.shared-server.plist
```
