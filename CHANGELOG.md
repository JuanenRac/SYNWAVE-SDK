# Changelog

All notable changes to this project are documented here.

## [Unreleased]

- Both clients read continuity, the recorder and the black box, set a mark, export a span and keep a capture (`continuity`, `recorder`, `recordings`, `recorder_marks` / `recorderMarks`, `mark_recording` / `markRecording`, `export_recording` / `exportRecording`, `blackbox`, `keep_capture` / `keepCapture`). All off as shipped on the server.

## [0.0.7] - Clients for the clock, the equipment profile and the new routes

- Both clients list the profiles of the RDS editor (`RDS_PROFILES`), with the new `rds2`: what `complete` shows and the RDS2 part. It is a view only; a server that does not take it refuses that preference.
- Both clients read the clock of the unit (`clock`): the time reference and the used tuning range of the OCXO with the date it is expected to run out. Simulation only; needs a SYNWAVE-SERVER that has the route.
- Shared lists synced with SYNWAVE-CORE: the administrator has the permission `programme` from the factory.
- Both clients read, preview, propose and set the single programme grid (`grid`, `preview_grid` / `previewGrid`, `import_grid` / `importGrid`, `set_grid` / `setGrid`). Off as shipped, simulation only; needs a SYNWAVE-SERVER that has it.
- Both clients read the equipment profile of the unit (`equipment`: what it is for, its power model and the functions to show) and, as a factory operation, fix it (`set_equipment` / `setEquipment`). They need a SYNWAVE-SERVER that has the routes.
- Both clients set the plan of the additional carriers of RDS2 (`set_rds2` / `setRds2`), shown back by `rds`. Simulation only; needs a SYNWAVE-SERVER that has it.

- Both clients read, launch and end the emergency warning (`ews`, `launch_ews`, `end_ews`) and read the status of SYNWAVE-BROADCAST (`broadcast`).
- Both clients set the general loudness leveller of the stations and the writing of ETI and EDI to files (`POST /api/stations/leveller` and `/files`).

- Screenshots of the README taken again from the current programs.

- Both clients call the routes of the level meters (one look and the server-sent event stream), the multiplex status, the EDI reception and its switches, the level calibration of the RF analyzer and the pairing by QR with discovery ([SCREENS.md](docs/SCREENS.md)), described in `tools/contracts/screens.openapi.yaml` with a contract test.
- README files and architecture page (eight languages) brought up to date with what is merged.

## [0.0.6] - Clients for several outputs, streaming stations, RDS sources and timetables

- README (eight languages) and architecture page: what the repository does today and the current number of automated tests.
- CI: a push starts the workflow only on `main`, so a pull request is checked once; the test against the server is run on a development machine.
- `set_stations_network()` / `setStationsNetwork()` and the `network` and `sources` station switches, as the current server offers them.
- `outputs()` (8 FM stations, 4 DAB multiplexes) and an optional `channel` on the DAB multiplex calls, in Python and TypeScript. The calls without it are unchanged.
- Both clients handle the DAB+ streaming stations of the server: read them and their levels, listen, add, change and remove stations, logos, the ensemble, the order, saved multiplexes, preview, monitor, the output and the switches of the editor (`stations`, `add_station`, `set_station_switches` / `stations`, `addStation`, `setStationSwitches` and the rest, see `docs/STATIONS.md`). Software with real audio; no RF. They need a SYNWAVE-SERVER that has these routes.
- Both clients give the channel modes the station service takes for a codec (`channel_modes` / `channelModes`), the licensed limit of a level refused for being above it (`licensed_limit_db` / `licensedLimitDb`) and why each setting of a refused change was refused (`setting_errors` / `settingErrors`).
- Both clients give 30 s, in place of 5 s, to the calls that send a password or a PIN (signing in, users, second factor, screen PIN): the server derives a key from it, and on a busy computer signing in could run out of time.
- Both clients read, replace and try the data sources of the RDS texts (`rds_sources`, `set_rds_sources`, `test_rds_source` / `rdsSources`, `setRdsSources`, `testRdsSource`).
- Both clients read and replace the output level timetable and set the licensed limit of the level (`power_timetable`, `set_power_timetable`, `set_power_limit` / `powerTimetable`, `setPowerTimetable`, `setPowerLimit`). Simulation only: no transmitter is commanded and no RF is switched on. Both need a SYNWAVE-SERVER that has these routes.

- Both clients can ask the RF analyzer for a smaller waterfall (`analyzer_waterfall(rows=, cols=)` / `analyzerWaterfall({ rows, cols })`): the newest rows only and fewer levels in each, keeping the peaks. It needs a SYNWAVE-SERVER that has these parameters.

## [0.0.5] - Clients for the new server routes

- TypeScript: the answer of `me()` may carry `equipment_settings`, for a PIN session of the screen.
- Both clients say that changing the output level ceiling in either direction needs `level_ceiling`, as the server now does.
- Both clients read what the screen of the equipment needs before anybody signs in (`panel`) and keep a PIN session open while somebody is there (`pin_touch`/`pinTouch`). They need a SYNWAVE-SERVER that has the routes.
- Both clients switch a fault of the simulated subsystem on or off (`set_simulator_fault`/`setSimulatorFault`), only on a server started with `SYNWAVE_SIMULATOR_CONTROL=1` and for a role that may simulate, and read the figures of `/metrics` with their own token (`metrics`). No equipment is touched.
- Both clients read the state of the multiplex of the DAB chain service, apply a new one with a confirmation and go back (`dab_multiplex`/`dabMultiplex`, `apply_dab_multiplex`/`applyDabMultiplex`, `revert_dab_multiplex`/`revertDabMultiplex`). They need a SYNWAVE-SERVER that has the routes and is set up for it. Simulation only.
- The TypeScript test against the server draws its PIN without bias.
- Both clients set the own PIN for the screen of the equipment and ask for a PIN session (`set_pin`/`setPin`, `pin_login`/`pinLogin`). They need a SYNWAVE-SERVER that has the routes and is set to accept PINs.
- Both clients renew the recovery codes of the second factor (`renew_recovery_codes`/`renewRecoveryCodes`). They need a SYNWAVE-SERVER that has the route.
- Tests of both clients against a real server for the nodes (read, enrol, remove and their refusals) and for signing in with a recovery code; the check that every account route has a client call now includes the nodes.

- Both clients: read and set the stored ceiling of the output level (`level_ceiling()` / `set_level_ceiling()`, `levelCeiling()` / `setLevelCeiling()`); shared lists with the permission `level_ceiling`.

- Both clients renew the time without a time reference (`renew_holdover`/`renewHoldover`): an order of a person, FM only, with a confirmation. It arms and starts nothing.

### Changed

- Project manifest: `evidence` is now `simulator`, from `tests/test_server.py` (the client against SYNWAVE-SERVER with its simulated subsystem). The maturity does not change; nothing has run on hardware.

## [0.0.4] - Clients for the new server routes

- Both clients ask to arm, activate and stop the simulated transmitter (`arm_request`/`armRequest`, `activate_request`/`activateRequest`, `stop_transmitter`/`stopTransmitter`) and read what became of an order (`transmit_order_status`/`transmitOrderStatus`). Simulation only; the server refuses arming unless it is switched on. The shared lists of SYNWAVE-CORE are synced.
### Changed

- README (eight languages): readings, history, settings, sessions, nodes, analyzer and notification channels under what is here today and the number of automated tests.
- The project manifest and the texts of the README files (eight languages) describe what the repository does today in place of calling it a skeleton.
- README screenshot of the health and state examples taken again against the current server.

### Added

- `verify_backup` / `verifyBackup` checks a backup without restoring it and `backup_schedule` / `backupSchedule` reads the backups the server makes by itself. They need a SYNWAVE-SERVER that has the routes.
- Both clients read the check before putting the unit to work and the report of a month, and read and change the preferences of the caller (`preflight`, `monthly_report` / `monthlyReport`, `preferences`, `write_preferences` / `writePreferences`). They need a SYNWAVE-SERVER that has the routes.
- `notifications` / `test_notification` (Python) and `notifications` / `testNotification` (TypeScript) read the channels that tell of alarms and queue a test notice. They need a SYNWAVE-SERVER that has the routes. None of them touches the transmitter.
- Both clients read the RF analyzer through the server: state, spectrum, waterfall, FM and DAB figures (`analyzer`, `analyzer_spectrum` / `analyzerSpectrum` and the rest). Levels are relative and uncalibrated.
- Both clients read the FM and DAB snapshots and the catalog of quantities, query and export the history of the readings, and read, change and roll back the settings (`fm_telemetry` / `fmTelemetry`, `history`, `export_history` / `exportHistory`, `write_settings` / `writeSettings`, `rollback_settings` / `rollbackSettings` and the rest). The telemetry items of the event follower carry the FM and DAB snapshots. The readings of the server are simulated and marked as such; none of these calls touches the transmitter.
- Both clients list and close the own sessions and, for an administrator, list every session, read what each role may do and sign a user out. All of this needs a SYNWAVE-SERVER that has the routes.
- `nodes`, `enrol_node` and `remove_node` (Python) and `nodes`, `enrolNode` and `removeNode` (TypeScript) read the nodes of the unit and enrol or remove one with `confirm`. They need a SYNWAVE-SERVER that has the routes. None of them touches the transmitter.

## [0.0.3] - Node calls in the clients and the input model

### Added

- The lists of states, error codes, roles and permissions of SYNWAVE-CORE in both clients (`synwave_sdk.shared`; exported by the TypeScript client), copied from its generated files with `tools/sync_contracts.py`. The `Role` type of the TypeScript client is now that list and includes `auditor`.
- Python and TypeScript clients cover programs, their source and emergency file, content streams and input modules. They need a SYNWAVE-SERVER that has the routes. None of them touches the transmitter.
- `audit_export` (Python) and `auditExport` (TypeScript) fetch the audit as a JSONL file with its final hash and signature. They need a SYNWAVE-SERVER that has the route.
- `verify_audit_trail` (Python) and `verifyAuditTrail` (TypeScript) ask whether the hash chain of the audit is whole and where it breaks. They need a SYNWAVE-SERVER that has the route.
- The MQTT readers give the version of the MQTT contract with the status (`contract`; none from a server that does not send it) and report a status of another major version as `invalid`. How to connect to a protected broker is described in `docs/INSTALL.md`.
- Python and TypeScript clients cover the programme timetable and RDS: the programme in force, the timetable, its preview, replacing it, the manual override and its release, the RDS settings and the traffic announcement (`docs/PROGRAMME.md`). None of them arms, enables, unmutes or mutes the transmitter; the server checks the permission of each change.
- Tests of the Python client against a local stand-in: method, path and body of every call, the session token after signing in and out, and refusals that are cut or have another shape.

### Changed

- README (eight languages) brought up to date from the shared sources: what is here today and the features row of the status table now say what is in the repository.
- Installing an update or going back takes the two steps the server asks for: the first call answers an identifier (`confirmation_id`, `confirmationId`) and the second gives the order with it. Code that made one call has to make both. `install_update` also takes a time for later, and `cancel_update` / `cancelUpdate` takes it back.

### Added

- Documentation of how to use the clients and how they are tested (`docs/INSTALL.md`, `docs/TESTING.md`).
- Python and TypeScript clients cover the server panel: information, logs, diagnostics and the confirmed restart.
- Python and TypeScript clients cover the routes of the server about the machine and its users: signing in and the own account, one-time codes, users, backup and restore, and updates by GitHub release or by package. `ApiError` has `reason`. Destructive calls need `confirm` set by the caller (`docs/ACCOUNTS.md`).
- Tests of both clients against a real server, and a check that every account and update route has a client call. CI builds the current `main` of SYNWAVE-SERVER and SYNWAVE-CORE, so the contract tests run there instead of being skipped.
- Screenshots in the README files (`docs/screenshots`), with `tools/screenshots.py` and the `Screenshots` workflow that take them again. The data shown is simulated.
- `mute_status` (Python) and `muteStatus` (TypeScript) read the request to mute (`mute_request`) from a transmitter view, a system view, a snapshot or the answer of the mute order: `REQUESTED`, `CONFIRMED`, `UNCONFIRMED` or `UNKNOWN`. `UNKNOWN` covers a server that does not report it, and a confirmation is only kept while the RF condition of the same view says muted. The mute order also accepts the answer 202 of a server that reports it.

### Changed

- README (eight languages) and architecture page brought up to date from the shared sources: both clients read the state of a request to mute RF.

## [0.0.2] - First release

### Added

- Manual package build (`package-build.yml`, started by hand): the Python wheel and source archive and the TypeScript client package, with `SHA256SUMS` and a build-provenance attestation. The files are not signed and no release is published by it.
- Tests of the Python client against a scripted socket: the WebSocket handshake refusals, frames of every length, masked and fragmented messages, pings, close frames with and without a code, the size limits, sends that fail, the read routes that had no test and the two reconnection paths of the event stream that none reached (coverage of the Python package goes from 94% to 100%).
- Python and TypeScript clients now take a token and cover the authenticated read routes of the server: who the token is (`me`), system, capabilities, transmitter, telemetry, alarms, configurations and events after the last one seen.
- Orders for the three actions a client may give: mute the RF output, acknowledge an alarm and clear a fault. The actor is the one of the token, each order gets its own identifier unless one is given, and the time is in UTC.
- A refusal of the server is raised as an error that keeps the HTTP status, the API code, the retry hint and the details (`ApiError`); an answer that is not an API envelope becomes `UNKNOWN`.
- No call arms or starts a transmission; a test keeps it so.
- Configuration transactions in the Python and TypeScript clients: create (on the generation the server has, unless one is given), stage, validate, prepare, commit, abort (also `discard`) and read one. A commit that finds an open safety condition raises the 423 `INTERLOCK_OPEN` error, and `ApiError.blockers` lists the conditions. Completing a transaction changes parameters only.
- A client of the WebSocket of events, `follow_events` (Python, standard library only) and `follow` (TypeScript): it sends the token, yields the snapshot, the events and the readings, and reconnects with a growing wait. After a reconnection it compares `boot_id` and `sequence`: the events missed are fetched and given once and in order, and when the server restarted or cannot give them all a new snapshot is given with its reason. A token the server refuses is an error and is not retried.
- Tests of both against a fake server (transaction routes and bodies, the 423 answer, the stream with its token, reconnection with the same boot, a new boot, events lost, a jump in the sequence, a refused token, the wait between attempts, stopping), and an example `examples/follow_events.py`.
- Tests against a local fake server for the token header, the events query, the command bodies and routes, the refusals and the single lookup of the actor (Python and TypeScript); example `examples/read_state.py`.

- A reader of the MQTT topics of the server in Python (`synwave_sdk.mqtt`) and TypeScript (`mqtt.ts`), written against the AsyncAPI contract of the server. The SDK has no MQTT library and opens no connection: `subscribe_all` / `subscribeAll` subscribes with the function of the client you use, with the quality of service of the contract, and `MqttFollower.feed` turns each message into a status, an event, the alarms or the readings. Events come once and in order; a jump in the sequence is filled from the events route when a fetch function is given, otherwise (or when the server cannot give them all) a `gap` item says to read the state again, and so does another `boot_id`. A message that does not match the contract, a retained reading or a status that does not say `inhibited` becomes an `invalid` item and is never raised. Nothing is published from the SDK.
- Tests of it with hand-fed messages and no broker, and a check of the topics, quality of service and retention against the contract of the server when its repository is next to this one (skipped otherwise).
- Tests of the limits and failures of the clients, without network or broker: refusals with odd bodies and odd details, addresses that are not http or https, escaping of identifiers in routes, the sequence zero, payloads that are not JSON or not objects, sequence numbers that are not whole, lists that are not lists of objects, retained messages, failing or odd answers of the fetch function, another boot, messages that make no sense on the event channel and snapshots whose state is not an object (Python and TypeScript).

### Fixed

- A refusal whose `details` is not an object (a text, a list, a number or `null`) no longer breaks `ApiError.blockers`: the details are then empty (Python raised `AttributeError`, TypeScript `TypeError` on `null`). An error body that is `null` is now an `UNKNOWN` refusal in TypeScript instead of a `TypeError`.
- The Python event follower skips a snapshot whose state is not an object instead of failing on it.
- The MQTT reader reports a gap when the events fetched after a jump skip a number in the middle, and the Python one no longer takes a boolean as a sequence number.

- A contract test of the Python client against the OpenAPI contract of the server API (`tests/test_contract.py`): with the transport replaced by a double, every client call must reach exactly one route and method of the contract, send only declared query names, and carry the action and target of its route; command bodies are checked against the command schema (required and allowed fields, non-empty texts, UTC time, at most 16 kB); a route added to the contract without a client call (or without a reason in the list of routes not covered yet) fails the test, and so does a call to a route that is not in the contract. It also checks that the copy of the contract in the server repository equals the one in the core repository. When neither repository is next to this one, every test is skipped with a message that says so.

- The same contract test for the TypeScript client (`typescript/tests/contract.test.ts`), with the same checks and the same list of routes not covered yet, and a reader of the contract written for it that needs no YAML library. It is skipped with a message when neither repository is next to this one.

- Read-only client calls for the recorded answer of a command (`operation`, by operation id) and for the audit trail of commands (`audit_events` / `auditEvents`; the role of the token needs the audit permission), in Python and TypeScript, with tests and with both routes taken out of the list of routes not covered in the two contract tests. The control of the simulator stays out of the public client, and a test keeps it so.

### Security

- The `wss` connection of the Python event client now refuses TLS older than 1.2 (the context sets `minimum_version` to TLS 1.2 on top of the default certificate and host name checks). The TypeScript client uses the platform WebSocket and sets no TLS context of its own. A test checks the minimum version without a network.

### Changed

- README in eight languages: what the repository holds today now names the configuration transactions and the event follower that reconnects without losing events.
- The name and e-mail of the author are now in the file headers and in an author section of the README in the eight languages.
- README (eight languages): SYNWAVE-UPDATER added to the related repositories.
- The workflows use the newer pinned versions of the actions they call.

## [0.0.1]

- Repository skeleton: Python and TypeScript clients of the health and information endpoints; tests.
