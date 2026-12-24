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
