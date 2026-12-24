# Accounts, backups and updates

The clients cover the routes of SYNWAVE-SERVER that are about the machine and its users. They are under `/api`, not under `/api/v1`, and are not part of the radio contract. None of them arms, unmutes or transmits.

| Python | TypeScript | Who may |
|---|---|---|
| `login`, `logout`, `account` | `login`, `logout`, `account` | anyone with an account |
| `change_password` | `changePassword` | the signed in user |
| `setup_two_factor`, `confirm_two_factor`, `stop_two_factor` | `setupTwoFactor`, `confirmTwoFactor`, `stopTwoFactor` | the signed in user |
| `renew_recovery_codes` | `renewRecoveryCodes` | the signed in user |
| `set_pin` | `setPin` | the signed in user |
| `pin_login` | `pinLogin` | a token of the security file that may read (the screen) |
| `panel` | `panel` | any token or PIN session |
| `pin_touch` | `pinTouch` | a PIN session |
| `users`, `create_user`, `change_user`, `delete_user` | `users`, `createUser`, `changeUser`, `deleteUser` | administrator |
| `sessions`, `close_session`, `close_other_sessions` | `sessions`, `closeSession`, `closeOtherSessions` | the signed in user |
| `all_sessions`, `roles`, `sign_out_user` | `allSessions`, `roles`, `signOutUser` | administrator |
| `audit_events`, `verify_audit_trail`, `audit_export` | `auditEvents`, `verifyAuditTrail`, `auditExport` | a role with the audit permission |
| `create_backup`, `restore_backup` | `createBackup`, `restoreBackup` | administrator |
| `verify_backup`, `backup_schedule` | `verifyBackup`, `backupSchedule` | administrator |
| `server_info`, `server_logs`, `diagnostics`, `restart_server` | `serverInfo`, `serverLogs`, `diagnostics`, `restartServer` | administrator |
| `nodes`, `enrol_node`, `remove_node` | `nodes`, `enrolNode`, `removeNode` | any role reads; administrator enrols and removes |
| `updates`, `check_github_update`, `upload_update`, `install_update`, `cancel_update`, `rollback_update` | `updates`, `checkGithubUpdate`, `uploadUpdate`, `installUpdate`, `cancelUpdate`, `rollbackUpdate` | administrator, service |

With the second factor on, one of the recovery codes can be given to `login` in place of the code of the application; each works once and the answer says how many are left (`recovery_codes_left`).

A server set for it (off by default) lets a user sign in on the screen of the equipment with a PIN. `pin_login` does not change the token of the client that asks: the answer carries the token of a short session, which reaches `/api/v1`, `pin_touch` and `logout` only and never administers; it arms and transmits only where the server is set to allow that from the screen. `panel` says whether PIN sign in is on, whether such a session may arm, after how many seconds without anybody it ends and whether the unit was ever set up.

`login` keeps the session token in memory and every later call uses it. A refusal is an `ApiError`; `reason` says why (`code_required`, `bad_code`, `confirmation_missing`, `disabled` and so on). Deleting a user, enrolling or removing a node, restoring, installing and going back need `confirm` set to true by the caller.

The request to mute is read with `mute_status` / `muteStatus`; only `CONFIRMED` means silent.

The server speaks plain HTTP: reach it over a network only behind a TLS proxy.

## Tests against the server

`tests/test_server.py` and `typescript/tests/server.test.ts` start a built SYNWAVE-SERVER named by `SYNWAVE_SERVER_DIR` and are skipped without it. CI builds the current `main` of the server and of SYNWAVE-CORE, so a new account or update route without a client call fails there.
