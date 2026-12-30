# AKOOL Model Hub CLI v0.3.0

Set up a new account from the terminal, create business keys in a provisioning job,
and check the account balance without copying a management credential into your shell history.

## Signing in

**The default login flow has changed.** `akool-mh login` now opens the browser.
Approve the connection once on the account page. The CLI stores the session in your
system keyring. If you previously entered a business key at the prompt, use
`akool-mh login --api-key` to keep that workflow.

```bash
akool-mh login
akool-mh status --json
akool-mh keys list --json
akool-mh balance --json
```

Select an existing key with `akool-mh keys use KEY_UUID`. For a new account,
`akool-mh keys create --name render --use` creates and selects one.

## Provisioning from scripts

Have your secret store inject `AKOOL_MODELHUB_MANAGE_API_KEY`. For a custom gateway,
also set `AKOOL_MODELHUB_BASE_URL`. Save a unique `PROVISION_ID` in the job record for
each intended key. Reuse the same ID and payload when retrying.

```bash
akool-mh keys create --name render --request-id "${PROVISION_ID:?}" --non-interactive --json
```

- Creation returns metadata by default. Add `--out NEW_FILE` on the first attempt
  to export a business key once. A replay returns the same UUID without the secret.
- Use `keys options` to inspect available models and pools. Only `keys create` accepts
  `pool_code`. Set model and IP access, RPM, monthly call limit and expiration with
  `--policy-file` on `keys create` or `keys update KEY_UUID`.
- Use `keys show`, `keys rename`, `keys enable`, `keys disable` and `keys delete` to manage existing keys.
  The default account limit is 10 undeleted business keys. Disabled and expired keys
  count toward it. Deletion frees a slot. There is no cumulative creation limit.

## Migration checklist

1. Move account balance checks to `akool-mh balance` using management access.
   Existing business keys retain their previous access until migrated.
2. Give workers a business key through `AKOOL_MODELHUB_API_KEY`. Newly provisioned
   task-only keys can submit tasks and read their own results and history. Supply
   known inputs with `--input-file`, `--prompt` or `-i`. Model discovery and pricing
   require a credential with those permissions.
3. When running jobs with management access, unset `AKOOL_MODELHUB_API_KEY` and
   pass `--key-uuid KEY_UUID` per job. Keep the same business key and request ID for retries.
4. Each account has at most one active static management key. Resetting or revoking
   it invalidates all management connections. Business keys remain active under
   their existing policies. To disconnect just this CLI, run `akool-mh logout`.

## Install or upgrade

After publication, install the standalone binary on macOS or Linux.

```bash
curl -fsSL https://raw.githubusercontent.com/AKOOL-Official/model-hub-cli/main/install.sh | bash -s -- --version 0.3.0
akool-mh --version
```

For an existing standalone install, use `akool-mh upgrade --target-version 0.3.0`.
The installer checks the download checksum and preserves saved settings.
Supported builds cover Apple Silicon and Intel Macs, and Linux arm64 and amd64
with glibc 2.35 or later. Windows and Alpine/musl builds are unavailable.
macOS binaries use ad-hoc signatures and do not have Apple notarization.

See the [CLI guide](https://github.com/AKOOL-Official/model-hub-cli/blob/v0.3.0/README.md)
for policy examples, troubleshooting and task recovery.
