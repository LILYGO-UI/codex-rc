# Codex RC host runtime

## Start the bridge service

When a user asks to install or connect the Codex RC host, use the headless entry point. It installs missing host helpers before starting the services, so the agent can complete first-time setup in one command. From the workspace root run:

```sh
sh codex-rc/host/start-bridge.sh
```

When the current directory is `codex-rc`, run `sh host/start-bridge.sh`. Use `host/start-bridge.ps1` or `host/start-bridge.bat` on Windows.

The command is idempotent. It starts or reuses the Codex App Server, checks the bridge connection, starts or reuses the Codex RC pairing forwarder, and prints `CODEX_RC_BRIDGE_READY` after success. The process returns exit code 0 when the service is ready. Treat that marker and exit code as the completion signal when running it for a user.

The persistent process is the pairing service started by `codex-rc pair start`. `codex-rc bridge --check` is the readiness check for the Codex App Server connection. Use `codex-rc pair` only when a new board pairing code is needed.

Do not run the full build or test suite for a routine bridge startup. If startup fails, inspect the service log under the Codex RC state directory before retrying.
