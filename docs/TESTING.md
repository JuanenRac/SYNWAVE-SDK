# Testing the SDK

```bash
./build-test.sh      # Linux, macOS
build-test.bat       # Windows
```

| Files | What they cover |
|---|---|
| `tests/test_client*.py`, `test_coverage_gaps.py`, `test_gaps*.py` | Python client: requests, answers, errors, edges |
| `test_events.py`, `test_mqtt.py`, `test_tls.py`, `test_mute.py` | live events, MQTT topics, TLS, request to mute |
| `test_contract.py`, `test_server.py` | agreement with SYNWAVE-CORE and against a real server; skipped when the sibling checkouts are not there, run in CI |
| `test_server_simulator.py`, `typescript/tests/simulator.test.ts` | simulator faults and `/metrics` against a real server; skipped without the sibling checkout, run in CI |
| `test_shared.py` | the lists of states, codes and permissions are the copied files of SYNWAVE-CORE and no source writes one again |
| `typescript/tests/` | the same for the TypeScript client |
