# Using the SDK

Both clients speak to SYNWAVE-SERVER and add no authority: the server checks every request. The API is a draft.

## Python (3.11 or newer, no dependencies)

```bash
pip install .
python examples/health.py
```

## TypeScript (Node.js 22 or newer)

The client is source in `typescript/src`; the package is private and not published to a registry. `npm --prefix typescript ci` installs what its type check and tests need.

## MQTT

The readers (`synwave_sdk.mqtt` and `typescript/src/mqtt.ts`) open no connection and hold no credentials: connect with the MQTT library you use and give it the address, user, password and authority of your broker there. Use `mqtts` to a broker on another computer and keep the check of its certificate on. Subscribe with `subscribe_all` / `subscribeAll` and publish nothing: the server takes no order by MQTT.

The retained status carries the version of the contract. The readers follow major version 1 and report another one as `invalid`.

The release pages carry built archives with `SHA256SUMS`; they may be older than `main`. Users, one-time codes, backups and updates are described in [ACCOUNTS.md](ACCOUNTS.md).
