# Programme timetable and RDS

| Python | TypeScript | Permission of the server |
|---|---|---|
| `programme`, `timetable`, `preview_programme`, `rds` | `programme`, `timetable`, `previewProgramme`, `rds` | read |
| `set_timetable`, `set_rds_settings` | `setTimetable`, `setRdsSettings` | configure |
| `override_programme`, `release_programme`, `set_traffic_announcement` | `overrideProgramme`, `releaseProgramme`, `setTrafficAnnouncement` | programme |

| `rds_sources`, `power_timetable` | `rdsSources`, `powerTimetable` | read |
| `set_rds_sources`, `test_rds_source`, `set_power_timetable` | `setRdsSources`, `testRdsSource`, `setPowerTimetable` | configure |
| `set_power_limit` | `setPowerLimit` | level_ceiling |

The data sources of the RDS texts are switched off until the RDS settings switch them on, and the output level timetable is off until `enabled`. The timetable only lowers the level and, like the rest of the server, commands no transmitter: its answer says `simulated`. A change of level is announced with the event `POWER_LEVEL_CHANGED`, which the event followers deliver like any other. The profile of the RDS editor of a person is the preference `rds_profile` (`write_preferences` / `writePreferences`), and every other setting of the editor travels in `set_rds_settings` / `setRdsSettings`.

The replacing calls need the `revision` that was read; the server answers STALE_REVISION when another change came first, and INVALID_SCHEMA with `details["problems"]` when the content is refused. None of these calls arms, enables, unmutes or mutes the transmitter, and the server checks the permission of every one.
