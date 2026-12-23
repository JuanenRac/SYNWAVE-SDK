# Using the SDK

Both clients speak to SYNWAVE-SERVER and add no authority: the server checks every request. The API is a draft.

## Python (3.11 or newer, no dependencies)

```bash
pip install .
python examples/health.py
```

## TypeScript (Node.js 22 or newer)

The client is source in `typescript/src`; the package is private and not published to a registry. `npm --prefix typescript ci` installs what its type check and tests need.

The release pages carry built archives with `SHA256SUMS`; they may be older than `main`. Users, one-time codes, backups and updates are described in [ACCOUNTS.md](ACCOUNTS.md).
