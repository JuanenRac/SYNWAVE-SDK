# Readings, history and settings

The clients cover the routes of SYNWAVE-SERVER under `/api/v1` for the readings and the settings. The server works on a simulated subsystem: every snapshot and every point of the history says its `origin`, and nothing has been measured on SYNWAVE hardware.

| Python | TypeScript | What |
|---|---|---|
| `telemetry`, `fm_telemetry`, `dab_telemetry` | `telemetry`, `fmTelemetry`, `dabTelemetry` | the readings in force and the FM and DAB snapshots |
| `quantity_catalog` | `quantityCatalog` | names, units, ranges and limits of every quantity |
| `history`, `export_history` | `history`, `exportHistory` | the readings kept between two times, as points or as CSV |
| `analyzer`, `analyzer_spectrum`, `analyzer_waterfall`, `analyzer_fm`, `analyzer_dab` | `analyzer`, `analyzerSpectrum`, `analyzerWaterfall`, `analyzerFm`, `analyzerDab` | what the RF analyzer last answered to the server; levels are relative and uncalibrated |
| `notifications`, `test_notification` | `notifications`, `testNotification` | the channels that tell of alarms, and a test notice (administrator) |
| `preflight`, `monthly_report` | `preflight`, `monthlyReport` | what blocks before putting the unit to work, and the figures of a month |
| `preferences`, `write_preferences` | `preferences`, `writePreferences` | language, theme and units of the caller |
| `settings`, `settings_catalog` | `settings`, `settingsCatalog` | the settings in force and what each one allows |
| `write_settings`, `rollback_settings` | `writeSettings`, `rollbackSettings` | change the settings, or go back to the values before the last change |

A change is applied whole or not at all; the `ApiError` says why in `details["errors"]`. A change that is not live needs `confirm`, and no setting arms or starts a transmission. The items of kind `telemetry` of the event follower also carry `fm` and `dab`.

## Simulator faults and metrics

`set_simulator_fault(fault, active)` / `setSimulatorFault` switches one fault of the simulated subsystem on or off, to try how a client answers to it (`fault` is one of `SimulatorFault` in the contract, for example `fan_failure` or `high_vswr`). It serves only against the simulator: the server offers the route when it is started with `SYNWAVE_SIMULATOR_CONTROL=1` (otherwise `NOT_FOUND`), and it takes the permission `simulate`. No equipment is touched.

`metrics(token)` reads `GET /metrics`, the figures of the server in the text format of Prometheus. The route has its own token: the server keeps its SHA-256 in `SYNWAVE_METRICS_TOKEN_SHA256`, that token opens nothing else, and the token of the client is not sent. Without the variable there is no such route and the call raises `ApiError`.

## Equipment profile

`equipment()` / `equipment()` reads what the unit is for (`purpose`: `FM`, `DAB` or `FM_DAB`), its `power_model`, and the `features`, `outputs` and `setting_groups` to show. Until the factory fixes a profile every function is available, and a server without this route has every function too.

`set_equipment(base_revision, profile, reason, confirm=True)` / `setEquipment(baseRevision, profile, reason, true)` is an operation of the factory, apart from the normal users: the server refuses it unless its factory switch is on and the token of its security file holds the permission `factory`. They need a SYNWAVE-SERVER that has the routes. Simulation only.

## Continuity, recorder and black box

`continuity`, `recorder`, `recordings`, `recorder_marks` / `recorderMarks`, `mark_recording` / `markRecording`, `export_recording` / `exportRecording`, `blackbox` and `keep_capture` / `keepCapture` call the routes of the server of the same names. All are off as shipped, none arms or activates a transmitter, and the recorded files are downloaded from the server itself.
