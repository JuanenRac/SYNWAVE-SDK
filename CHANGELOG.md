# Changelog

All notable changes to this project are documented here.

## [Unreleased]

### Added

- Python and TypeScript clients now take a token and cover the authenticated read routes of the server: who the token is (`me`), system, capabilities, transmitter, telemetry, alarms, configurations and events after the last one seen.
- Orders for the three actions a client may give: mute the RF output, acknowledge an alarm and clear a fault. The actor is the one of the token, each order gets its own identifier unless one is given, and the time is in UTC.
- A refusal of the server is raised as an error that keeps the HTTP status, the API code, the retry hint and the details (`ApiError`); an answer that is not an API envelope becomes `UNKNOWN`.
- No call arms or starts a transmission; a test keeps it so.
- Configuration transactions in the Python and TypeScript clients: create (on the generation the server has, unless one is given), stage, validate, prepare, commit, abort (also `discard`) and read one. A commit that finds an open safety condition raises the 423 `INTERLOCK_OPEN` error, and `ApiError.blockers` lists the conditions. Completing a transaction changes parameters only.
- A client of the WebSocket of events, `follow_events` (Python, standard library only) and `follow` (TypeScript): it sends the token, yields the snapshot, the events and the readings, and reconnects with a growing wait. After a reconnection it compares `boot_id` and `sequence`: the events missed are fetched and given once and in order, and when the server restarted or cannot give them all a new snapshot is given with its reason. A token the server refuses is an error and is not retried.
- Tests of both against a fake server (transaction routes and bodies, the 423 answer, the stream with its token, reconnection with the same boot, a new boot, events lost, a jump in the sequence, a refused token, the wait between attempts, stopping), and an example `examples/follow_events.py`.
- Tests against a local fake server for the token header, the events query, the command bodies and routes, the refusals and the single lookup of the actor (Python and TypeScript); example `examples/read_state.py`.

### Security

- The `wss` connection of the Python event client now refuses TLS older than 1.2 (the context sets `minimum_version` to TLS 1.2 on top of the default certificate and host name checks). The TypeScript client uses the platform WebSocket and sets no TLS context of its own. A test checks the minimum version without a network.

### Changed

- README in eight languages: what the repository holds today now names the configuration transactions and the event follower that reconnects without losing events.
- The name and e-mail of the author are now in the file headers and in an author section of the README in the eight languages.
- README (eight languages): SYNWAVE-UPDATER added to the related repositories.
- The workflows use the newer pinned versions of the actions they call.

## [0.0.1]

- Repository skeleton: Python and TypeScript clients of the health and information endpoints; tests.
