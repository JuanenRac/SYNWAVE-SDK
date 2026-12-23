# SYNWAVE-SDK architecture

Client libraries for programs that use the public API of SYNWAVE.

They only use what SYNWAVE-SERVER publishes, with the contracts of SYNWAVE-CORE. Python and TypeScript come first.

The lists of states, error codes, roles and permissions are not written here: `synwave_sdk.shared` and `typescript/src/shared.ts`
are the files SYNWAVE-CORE generates, copied with `tools/sync_contracts.py`.

Flow: Your program (Python or TypeScript) -> SYNWAVE-SDK (client) -> SYNWAVE-SERVER (public API).

## Today

A Python client and a TypeScript client with a token: health, information, who you are, readings, alarms and events, configuration transactions, a follower of the WebSocket of events that reconnects without losing events, and the orders to mute the RF output, acknowledge an alarm and clear a fault. Server refusals arrive as errors with their code. No call arms or transmits. Tests included. Both clients also read the state of a mute request: requested, confirmed, not confirmed or unknown. They also cover signing in, users, one-time codes, backups, program updates (with their two confirmation steps) and the server panel.

![Architecture](../images/architecture.svg)
