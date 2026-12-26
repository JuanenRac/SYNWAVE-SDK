# SYNWAVE-SDK architecture

Client libraries for programs that use the public API of SYNWAVE.

They only use what SYNWAVE-SERVER publishes, with the contracts of SYNWAVE-CORE. Python and TypeScript come first.

Flow: Your program (Python or TypeScript) -> SYNWAVE-SDK (client) -> SYNWAVE-SERVER (public API).

## Today

A Python client and a TypeScript client with a token: health, information, who you are, readings, alarms and events, configuration transactions, a follower of the WebSocket of events that reconnects without losing events, and the orders to mute the RF output, acknowledge an alarm and clear a fault. Server refusals arrive as errors with their code. No call arms or transmits. Tests included. Both clients also read the state of a mute request: requested, confirmed, not confirmed or unknown. They also cover signing in, users, one-time codes, backups, program updates (with their two confirmation steps) and the server panel. Both also read the FM and DAB snapshots and the catalog of quantities, query and export the history of the readings, read, change and roll back the settings, list and close sessions, read, enrol and remove nodes, read the RF analyzer through the server (levels relative and uncalibrated) and read the notification channels and queue a test notice. The readings of the server are simulated and marked as such. Both also handle the data sources of the RDS texts and the output level timetable (simulation only). Both also handle the DAB+ streaming stations of the server and their multiplex (software with real audio, no RF), and give the licensed limit when a level above it is refused ([STATIONS.md](STATIONS.md)).

Both clients also read and set the single programme grid, read and, as a factory operation, fix the equipment profile, set the plan of the RDS2 carriers and launch or end the emergency warning; all in simulation, with a SYNWAVE-SERVER that has these routes.

![Architecture](../images/architecture.svg)
