# SYNWAVE-SDK architecture

Client libraries for programs that use the public API of SYNWAVE.

They only use what SYNWAVE-SERVER publishes, with the contracts of SYNWAVE-CORE. Python and TypeScript come first.

Flow: Your program (Python or TypeScript) -> SYNWAVE-SDK (client) -> SYNWAVE-SERVER (public API).

## Today

A Python client and a TypeScript client for the health and information endpoints, with tests.

![Architecture](../images/architecture.svg)
