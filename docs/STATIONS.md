# Streaming stations and the licensed level limit

## DAB+ streaming stations

Routes of the server under `/api/stations`, not part of `/api/v1`. The station service is software on the computer of the server with real audio; it makes ETI and EDI and nothing is transmitted. `stations()` answers `enabled` false when no station service is set up, and every order is then refused (`reason` = `stations_not_enabled`).

| Python | TypeScript | What it does |
|---|---|---|
| `stations`, `station_levels` | `stations`, `stationLevels` | read the stations, the multiplex and the levels |
| `station_logo`, `listen_station` | `stationLogo`, `listenStation` | the picture, and the audio (16 bit PCM, 48 kHz, stereo) |
| `add_station`, `change_station`, `remove_station` | `addStation`, `changeStation`, `removeStation` | the stations |
| `upload_station_logo`, `remove_station_logo` | `uploadStationLogo`, `removeStationLogo` | their logos |
| `set_ensemble`, `order_stations`, `station_setup` | `setEnsemble`, `orderStations`, `stationSetup` | the multiplex and the saved ones |
| `set_station_output`, `preview_station`, `monitor_station` | `setStationOutput`, `previewStation`, `monitorStation` | output, test of a stream, monitor |
| `set_station_switches` | `setStationSwitches` | turn functions of the editor on or off |

Reading needs `read`; changing needs `configure` or `administer`.

- **Channel mode.** `channel_mode` is `stereo`, `mono`, `joint_stereo`, `dual_mono` or `parametric_stereo`. The service says which it takes for each codec; ask `channel_modes(view, "dab+")` / `channelModes(view, "dab+")`. When the list is empty, do not send the field: the audio goes out in stereo.
- **HE-AAC.** `sbr` is off unless it is sent as true, and only where the report says `sbr_available`.
- **Switches.** `edit`, `ensemble`, `order`, `setups`, `output`, `preview`, `listen`, `monitor` and `levels` are on as shipped. An order of one that is off is refused with `reason` = `feature_off` and `details["feature"]`. Stopping the output, the monitor or the preview is never refused.
- **Refusals.** A station that is not accepted has `reason` = `station_not_accepted` with `details["field"]`, `details["code"]` and `details["params"]`.

```python
view = client.stations()
station = {"name": "News", "url": "http://radio.example/stream"}
if "mono" in channel_modes(view, "dab+"):
    station["channel_mode"] = "mono"
client.add_station(station)
client.set_station_output(True)
```

## Level above the licensed limit

Writing `fm.<channel>.level_db` above the licensed limit, or going back to such a value, is refused and nothing of the change is applied. The `ApiError` has `reason` = `above_licensed_limit`, the limit in `licensed_limit_db` / `licensedLimitDb` and the refused settings in `setting_errors` / `settingErrors`. The administrator sets the limit with `set_power_limit` / `setPowerLimit`.
