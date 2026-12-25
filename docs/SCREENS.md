# Level meters, multiplex status, reception, calibration and pairing

Routes of the server under `/api`, apart from `/api/v1`. Their OpenAPI description is `tools/contracts/screens.openapi.yaml`, and both clients are tested against it. Nothing here transmits.

| Python | TypeScript | What it does |
|---|---|---|
| `levels`, `follow_levels` | `levels`, `followLevels` | the level meters, one look or up to 30 a second (server-sent events) |
| `mux_status` | `muxStatus` | stations, multiplex chains, output files, services and computer |
| `reception`, `switch_reception` | `reception`, `switchReception` | the EDI reception of the computer and its switches |
| `calibration`, `calibrate` | `calibration`, `calibrate` | level calibration profiles of the RF analyzer |
| `pairing_settings`, `set_pairing` | `pairingSettings`, `setPairing` | pairing by QR and discovery, both off as shipped |
| `pairing_code`, `read_pairing` | `pairingCode`, `readPairing` | the one time code of the QR |

Calibration actions and their fields: `enable` (`enabled`), `measure_level` (`reference_hz`, `reference_dbm`), `measure_frequency` (`reference_hz`, `method`), `save` (`name`, `antenna`, `attenuator_db`, `span_hz`), `discard`, `select` (`profile` or none), `delete` (`name`).

```python
for frame in client.follow_levels(rate=25, kinds=["station"]):
    for meter in frame["meters"]:
        print(meter["id"], meter["peak_dbfs"], "simulated" if meter["simulated"] else "measured")
```

A meter with `simulated` true must be shown as simulated.
