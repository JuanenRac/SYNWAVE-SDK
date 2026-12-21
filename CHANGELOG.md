# Changelog

All notable changes to this project are documented here.

## [Unreleased]

### Added

- Python and TypeScript clients now take a token and cover the authenticated read routes of the server: who the token is (`me`), system, capabilities, transmitter, telemetry, alarms, configurations and events after the last one seen.
- Orders for the three actions a client may give: mute the RF output, acknowledge an alarm and clear a fault. The actor is the one of the token, each order gets its own identifier unless one is given, and the time is in UTC.
- A refusal of the server is raised as an error that keeps the HTTP status, the API code, the retry hint and the details (`ApiError`); an answer that is not an API envelope becomes `UNKNOWN`.
- No call arms or starts a transmission; a test keeps it so.
- Tests against a local fake server for the token header, the events query, the command bodies and routes, the refusals and the single lookup of the actor (Python and TypeScript); example `examples/read_state.py`.

### Changed

- The name and e-mail of the author are now in the file headers and in an author section of the README in the eight languages.
- README (eight languages): SYNWAVE-UPDATER added to the related repositories.
- The workflows use the newer pinned versions of the actions they call.

## [0.0.1]

- Repository skeleton: Python and TypeScript clients of the health and information endpoints; tests.
