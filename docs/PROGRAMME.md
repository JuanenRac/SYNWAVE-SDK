# Programme timetable and RDS

| Python | TypeScript | Permission of the server |
|---|---|---|
| `programme`, `timetable`, `preview_programme`, `rds` | `programme`, `timetable`, `previewProgramme`, `rds` | read |
| `set_timetable`, `set_rds_settings` | `setTimetable`, `setRdsSettings` | configure |
| `override_programme`, `release_programme`, `set_traffic_announcement` | `overrideProgramme`, `releaseProgramme`, `setTrafficAnnouncement` | programme |

The two replacing calls need the `revision` that was read; the server answers STALE_REVISION when another change came first, and INVALID_SCHEMA with `details["problems"]` when the content is refused. None of these calls arms, enables, unmutes or mutes the transmitter, and the server checks the permission of every one.
