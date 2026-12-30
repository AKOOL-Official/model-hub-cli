<div align="center">

# AKOOL Model Hub CLI

**Manage business keys, explore models and run AI tasks from your terminal.**

[![Version: 0.3.0 preview](https://img.shields.io/badge/version-0.3.0_preview-2563eb)](#install)
[![License: MIT](https://img.shields.io/badge/license-MIT-16a34a)](LICENSE)

[Install](#install) · [Sign in and manage keys](#authorization-and-key-management) · [Walkthrough](#walkthrough) · [Inputs](#command-line-inputs) · [Commands](#command-reference) · [Troubleshooting](#troubleshooting)

</div>

`akool-mh` lets you search models, inspect their inputs, estimate prices and run generation
from your terminal. The standalone binary needs no Git, Python or Node.js.

## Install

This guide covers **v0.3.0**. The installer downloads the latest published
[GitHub Release](https://github.com/AKOOL-Official/model-hub-cli/releases/latest).
Check `akool-mh --version` before using the new commands. If it reports an older
version, `login` still prompts for a business key and the `keys` commands are unavailable.
For pre-release testing, use a matching build from your integration team.

On **macOS or Linux**, install the latest public version with the following command.

```bash
curl -fsSL https://raw.githubusercontent.com/AKOOL-Official/model-hub-cli/main/install.sh | bash
```

**Example after v0.3.0 is published**

```text
Installed akool-mh 0.3.0 at /Users/alex/.local/bin/akool-mh
```

The installer selects your platform, verifies its SHA256 checksum and installs to
`~/.local/bin` without `sudo`. Check your installed version:

```bash
akool-mh --version
```

**Expected for this guide**

```text
AKOOL Model Hub CLI 0.3.0
```

If the command is not found, follow the installer's PATH instructions. For the current
terminal, run `export PATH="$HOME/.local/bin:$PATH"`; add the same line to `~/.zshrc`
or `~/.bashrc` to keep it for new terminals.

<details>
<summary><strong>Platforms and installation alternatives</strong></summary>

| Platform | Build and test environment |
| --- | --- |
| macOS · Apple Silicon (arm64) | macOS 14 |
| macOS · Intel (amd64) | macOS 15 |
| Linux · amd64 / arm64 | Ubuntu 22.04, glibc 2.35+ |

Windows and Alpine/musl binaries are not currently provided. macOS binaries are ad-hoc
signed, not Apple notarized.

Once v0.3.0 is listed in GitHub Releases, you can pin it explicitly.

```bash
curl -fsSL https://raw.githubusercontent.com/AKOOL-Official/model-hub-cli/main/install.sh | bash -s -- --version 0.3.0
```

This prints the same installation message shown above. Add `--install-dir ~/.local/bin`
after `bash -s --` to choose a directory. The script needs Bash, curl and either
`shasum` or `sha256sum`; you can inspect [install.sh](install.sh) before running it.

**Python 3.11+ alternative:** obtain the CLI wheel and the matching
`akool-modelhub-sdk==0.1.0` wheel from your integration contact. With both files in the
same directory, run:

```bash
python -m pip install --find-links . ./akool_modelhub_cli-0.3.0-py3-none-any.whl
```

Pip reports the installed packages. Neither Python package is published to a public
registry yet; use the standalone installer for the simplest setup.

</details>

## Authorization and key management

### Choose a credential

| I want to… | Sign in with | What it allows |
| --- | --- | --- |
| Manage the account from my computer | `akool-mh login` | Approve once in the browser, then manage all business keys and read the balance. The CLI keeps session tokens in the system keyring. |
| Provision keys from a trusted script | `AKOOL_MODELHUB_MANAGE_API_KEY` | The same account-wide access without an interactive prompt. Each account can have one active static management key. |
| Run tasks in an application | `akool-mh login --api-key` or `AKOOL_MODELHUB_API_KEY` | A new task-only business key can submit tasks and read its own results and history. It cannot change policy, list models or read the account balance. |

Keys created through the management API use task-only access. Older business keys may keep
their existing permissions during migration. Move balance checks to `akool-mh balance` with
management access before migrating those keys. Keep business keys in workers and reserve
management access for trusted operators or provisioning jobs.

### Get started in a browser

Run the following commands on a machine with a browser and a working system keyring.
Sign in on the authorization page and complete the email or authenticator check.
You can start with an empty account without copying a secret.

```bash
akool-mh login
akool-mh status --json
akool-mh keys list --json
akool-mh balance --json
```

For an existing business key, replace `KEY_UUID` with the `uuid` from the list and run
`akool-mh keys use KEY_UUID`. To create and select a new one, run this once.

```bash
akool-mh keys create --name render --use --json
```

Selection is saved per account and API root. You can now [run a model](#walkthrough).
For a single command, use `--key-uuid KEY_UUID` instead of changing the saved selection.

### Manage keys from scripts

In the portal, open **API Keys** and issue the account management key. Store the value
when it is shown. Have your secret manager inject it as `AKOOL_MODELHUB_MANAGE_API_KEY`.
Keep secrets out of command arguments, source files and logs. For a custom deployment,
also set `AKOOL_MODELHUB_BASE_URL` to that environment's trusted URL.

Supply a stable `PROVISION_ID` from your job record. Save it **before** the first attempt
and use a new value for each intended key. Use 1–128 ASCII letters, digits, periods, underscores, colons or hyphens.

```bash
: "${PROVISION_ID:?Set a unique ID for this provisioning operation}"
akool-mh status --json
akool-mh keys options --json
akool-mh keys create --name render --request-id "$PROVISION_ID" --non-interactive --json
akool-mh keys list --skip 0 --limit 20 --json
```

Use the returned `uuid` for subsequent commands. The default response contains metadata
only. If the response is lost, repeat the same ID and payload. A replay returns the same
UUID with `replayed: true` and leaves the selected key unchanged. A different payload
with the same ID returns 409. Reusing the ID of a deleted key returns 410.

To export a business key for another service, add `--out NEW_FILE` **on the first
creation**. The CLI creates a new private file with mode `0600` and refuses to overwrite
an existing path. A replay cannot reveal the secret again. If the export is interrupted,
check for an empty file and inspect the key by UUID before deciding whether to replace it.

The default limit is **10 undeleted business keys** per account. It can be configured
per account. Disabled and expired keys count toward the limit. Deleting a key frees a slot.
There is no lifetime creation limit. Check `capacity.limit`, `used` and `remaining` in
`akool-mh status --json` before a batch.

### Set policy and manage existing keys

Get valid model IDs and pool codes from `akool-mh keys options --json`. Save only
the fields you want to change in `policy.json`. This example sets the requests per
minute and the monthly call limit while clearing the expiration date.

```json
{"rate_limit_per_minute":60,"monthly_quota":500,"expires_at":null}
```

```bash
akool-mh keys show KEY_UUID --json
akool-mh keys update KEY_UUID --policy-file policy.json --json
akool-mh keys rename KEY_UUID --name render-worker --json
```

| Policy field | Meaning |
| --- | --- |
| `allowed_models` | Array of permitted model IDs within the account's access. |
| `allowed_ips` | Array of allowed client IP addresses. Check the actual outbound IP before restricting access. |
| `pool_code` | Resource pool for future tasks. Choose a pool compatible with the selected models. Conflicting routing or incomplete historical records can block a change. |
| `rate_limit_per_minute` | Requests per minute for this key. |
| `monthly_quota` | Monthly call limit. Changing it preserves existing usage. Set to `null` to clear it. |
| `expires_at` | Timestamp with a time zone, such as `2030-01-01T00:00:00Z`. Set to `null` to remove expiration. |

`keys create` also accepts `--policy-file`. An update preserves omitted fields.
`keys disable KEY_UUID` pauses access for every caller. Use `keys enable KEY_UUID` to
resume. Only run `akool-mh keys delete KEY_UUID --yes` when you intend to permanently
revoke the business key.

### Run with a business key alone

For an existing key, use the hidden terminal prompt with `akool-mh login --api-key`.
In a worker, inject `AKOOL_MODELHUB_API_KEY` from your secret store. This variable takes
precedence for task calls. Unset it before using `keys use`, `keys create --use` or
`--key-uuid`. Also remove any management credential from worker environments.

Use known inputs with a task-only key. The following example submits a **billable** task.
Replace the sample model and file with valid inputs. Save the returned `task_uuid`.

```bash
akool-mh run example/video-generator --input-file input.json --json
akool-mh result TASK_UUID --json
akool-mh history --limit 10 --json
```

You can also pass `--prompt` or `-i KEY=VALUE`. Dynamic model flags, model-specific
help, discovery and pricing require management access with a selected business key or
a legacy key with the appropriate permissions.

## Walkthrough

> [!NOTE]
> The examples below use the **fictional model `example/video-generator`**, a sample task
> ID, illustrative prices and an example result URL. Replace the model ID with one returned
> by your own `models` command and the task ID with your own task's ID. They are written
> directly in each command, so no Shell variables are needed.
>
> Outputs labeled **excerpt** show selected fields. Your actual response may contain more
> fields; model inputs, prices and output URLs depend on your model and account.

### 1. Verify your connection

This walkthrough assumes [management access and a selected business key](#get-started-in-a-browser).
If you have only a task-only credential, use [the business key workflow](#run-with-a-business-key-alone).

```bash
akool-mh status --json
```

**Example management session (excerpt)**

```json
{
  "authenticated": true,
  "credential_source": "browser",
  "base_url": "https://maas.akool.com/api/v1",
  "capacity": {"limit": 10, "used": 1, "remaining": 9}
}
```

The default URL is `https://maas.akool.com`. For FAT, run
`akool-mh login --base-url https://maas-fat.akool.io` and approve the connection on
the FAT site. Select a business key in that environment. The CLI appends `/api/v1` once
and remembers the browser session's API root. Use management keys only with the gateway
for which they were issued.

### 2. Find a model

```bash
akool-mh models video --limit 1
```

**Example output (excerpt):**

```json
{
  "items": [
    {
      "model_id": "example/video-generator",
      "name": "Example Video Generator",
      "task_type": "video"
    }
  ],
  "total": 1,
  "skip": 0,
  "limit": 1
}
```

Use the returned `model_id` in subsequent commands. Results include only models your API
key can access. Search with another keyword, such as `image`, or omit the keyword to browse.

### 3. Inspect its parameters

```bash
akool-mh run example/video-generator --help
```

**Example output (model input excerpt):**

```text
Model inputs for "example/video-generator":
  --prompt, -p  [string] (required)
    description: "Describe the video to generate."
  --duration  [enum]
    enum: [5, 10]
    default: 5
  --aspect_ratio  [enum]
    enum: ["16:9", "9:16"]
    default: "16:9"
```

This example model accepts `--prompt`, `--duration` and `--aspect_ratio`. Your model's
options may differ. Model-specific help requires model discovery and reads the schema without
creating a task. `akool-mh run --help` shows generic help offline.

<details>
<summary><strong>View the input and output Schema</strong></summary>

```bash
akool-mh schema example/video-generator
```

**Example output (excerpt):**

```json
{
  "model_id": "example/video-generator",
  "input_schema": {
    "type": "object",
    "properties": {
      "prompt": {
        "type": "string",
        "description": "Describe the video to generate."
      },
      "duration": {
        "enum": [
          5,
          10
        ],
        "default": 5
      },
      "aspect_ratio": {
        "enum": [
          "16:9",
          "9:16"
        ],
        "default": "16:9"
      }
    },
    "required": [
      "prompt"
    ]
  },
  "output_schema": {
    "type": "object",
    "properties": {
      "video_url": {
        "type": "string",
        "format": "uri"
      }
    }
  }
}
```

The full response also includes other advertised input fields, the Schema hash, warnings
and any model examples. `output_schema` describes what to expect in a completed task's output.

</details>

### 4. Preview the price

```bash
akool-mh price example/video-generator \
  --prompt "A slow camera pan across a mountain lake" \
  --duration 5 \
  --aspect_ratio 16:9
```

**Example output (excerpt; amounts are illustrative):**

```json
{
  "list_price": 0.05,
  "discount_rate": 1.0,
  "final_price": 0.05,
  "you_save": 0.0,
  "binding": false
}
```

This does not generate media. `binding: false` means the result is an estimate, not a
binding charge. Use the same inputs when you submit the task.

### 5. Generate and wait

The following command submits **one billable generation task**:

```bash
akool-mh run example/video-generator \
  --prompt "A slow camera pan across a mountain lake" \
  --duration 5 \
  --aspect_ratio 16:9 \
  --wait
```

The CLI prints a task ID to **stderr** before submission:

```text
Task ID: 8f6c2d7a-3b91-4e65-9a02-6c7d8e9f0123
```

When the task completes, **stdout** contains the result. **Example output (excerpt):**

```json
{
  "task_uuid": "8f6c2d7a-3b91-4e65-9a02-6c7d8e9f0123",
  "model_id": "example/video-generator",
  "status": "completed",
  "output": {
    "video_url": "https://example.com/results/lake.mp4"
  },
  "amount": 0.05,
  "error": null
}
```

`status: completed` means the task finished. Read the model-specific fields in `output`;
this example returns a video URL. There is no universal `outputs[0]` field, and the CLI
does not automatically download the media.

<details>
<summary><strong>Submit without waiting</strong></summary>

As an alternative to the command above, omit `--wait`:

```bash
akool-mh run example/video-generator \
  --prompt "A slow camera pan across a mountain lake" \
  --duration 5 \
  --aspect_ratio 16:9
```

**Example output (excerpt):**

```json
{
  "task_uuid": "8f6c2d7a-3b91-4e65-9a02-6c7d8e9f0123",
  "status": "pending",
  "estimated_time": 20,
  "output": null
}
```

Keep the returned task ID and check it with `result`. Each new `run` normally creates a
new generation; use `result` to check an existing task instead of submitting again.

</details>

### 6. Check or resume the task

Use the `task_uuid` returned by your own submission:

```bash
akool-mh result 8f6c2d7a-3b91-4e65-9a02-6c7d8e9f0123 --wait --timeout 600
```

**Example output after completion (excerpt):**

```json
{
  "task_uuid": "8f6c2d7a-3b91-4e65-9a02-6c7d8e9f0123",
  "model_id": "example/video-generator",
  "status": "completed",
  "output": {
    "video_url": "https://example.com/results/lake.mp4"
  },
  "amount": 0.05,
  "error": null
}
```

Omit `--wait` to check once. A timeout or Ctrl-C stops local waiting and **does not cancel
the backend task**. You can run `result` again with the same ID.

<details>
<summary><strong>View task history</strong></summary>

```bash
akool-mh history --limit 1
```

**Example output (excerpt):**

```json
{
  "items": [
    {
      "task_uuid": "8f6c2d7a-3b91-4e65-9a02-6c7d8e9f0123",
      "model_id": "example/video-generator",
      "status": "completed",
      "output": {
        "video_url": "https://example.com/results/lake.mp4"
      }
    }
  ],
  "total": 1,
  "skip": 0,
  "limit": 1,
  "visibility": "api_key"
}
```

For a management session or a task-only business key, history is scoped to the business key used.
Legacy credentials may return account-wide history. Check `visibility` and query `result`
with the same business key that submitted the task. Use `--model example/video-generator` to filter.

</details>

## Command-line inputs

Use the model's **exact field name** as `--FIELD VALUE`, after the model ID. The CLI reads
its current Schema, converts types and validates the inputs before submission. Underscores
and hyphens are distinct: `aspect_ratio` becomes `--aspect_ratio`.

| Schema type | Example argument | Behavior |
| --- | --- | --- |
| String | `--prompt "A red ceramic cup"` | Preserves the text |
| Number / integer | `--duration 5` | Converts to a number and checks constraints |
| Boolean | `--enhance` or `--enhance false` | Bare flag means `true` |
| Enum | `--aspect_ratio 16:9` | Accepts only advertised choices |
| Array | `--image_urls https://example.com/a.png --image_urls https://example.com/b.png` | Collects values in order; a JSON array also works |
| Object | `--settings '{"seed":123}'` | Parses a JSON object |
| Numeric-looking string | `--voice_id 00123` | Preserves `00123` when the Schema expects a string |

These are syntax examples; a field must exist in the selected model's Schema. Quote spaces
and shell characters. For text beginning with a dash, use `--prompt="--keep this text"`.
Omitted inputs are not filled with client-side defaults.

<details>
<summary><strong>Use -p or -i, including reserved field names</strong></summary>

`-p` is a shortcut for `--prompt`. `-i KEY=VALUE` works for every model input. These three
commands pass the same prompt and return the same kind of price response:

```bash
akool-mh price example/video-generator --prompt "A red ceramic cup"
akool-mh price example/video-generator -p "A red ceramic cup"
akool-mh price example/video-generator -i 'prompt=A red ceramic cup'
```

**Example output for each command (excerpt):**

```json
{
  "final_price": 0.05,
  "binding": false
}
```

CLI controls such as `--wait`, `--json` and `--timeout` keep their own meanings. For a model
field also called `timeout`, use `-i timeout=30`; `--timeout 600` still controls how long
the CLI waits. Model-specific help marks these collisions.

`-i` parses valid JSON and otherwise uses a string. To force a numeric-looking string,
write `-i 'voice_id="00123"'`. It can also pass unusual field names or additional inputs
allowed by the Schema. Dynamic long flags only accept advertised fields.

</details>

<details>
<summary><strong>Optional JSON files and input precedence</strong></summary>

Files are useful for long arrays, nested objects or saved inputs, but are not required.
For example, save this as `input.json`:

```json
{
  "prompt": "A slow camera pan across a mountain lake",
  "duration": 5,
  "aspect_ratio": "16:9"
}
```

```bash
akool-mh price example/video-generator --input-file input.json
```

This produces the same price response shown in step 4. `--input-file -` reads from stdin.
You can override file fields with command-line options.

Precedence: **JSON file → model flags (including `-p`) → `-i KEY=VALUE`**, regardless of
argument order. Repeated scalar flags use the last value; repeated array flags collect values.

</details>

## Scripts and JSON output

For this price preview, use management access and select a key or pass `--key-uuid KEY_UUID`.
See [script setup](#manage-keys-from-scripts) for unattended authentication.

Add `--json` to get one compact JSON value on stdout:

```bash
akool-mh price example/video-generator \
  --prompt "A slow camera pan across a mountain lake" \
  --duration 5 \
  --aspect_ratio 16:9 \
  --json
```

**Example output:**

```json
{"request_id": "example-response-id", "list_price": 0.05, "discount_rate": 1.0, "final_price": 0.05, "discount_reason": null, "you_save": 0.0, "pricing_window": null, "binding": false}
```

`--json` controls **output formatting**, not input format. Diagnostics and task-ID notices
remain on stderr. Check the exit code and the task's `status`: a successful submission can
still be pending.

<details>
<summary><strong>Explicit request IDs and recovery</strong></summary>

For automation, create and save a unique request ID before submission. Supply it directly:

```bash
akool-mh run example/video-generator \
  --prompt "A slow camera pan across a mountain lake" \
  --duration 5 \
  --aspect_ratio 16:9 \
  --request-id 8f6c2d7a-3b91-4e65-9a02-6c7d8e9f0123
```

**Example output (excerpt):**

```json
{
  "task_uuid": "8f6c2d7a-3b91-4e65-9a02-6c7d8e9f0123",
  "status": "pending",
  "estimated_time": 20,
  "output": null
}
```

Use your own saved UUID or unique ID of at most 36 characters, not this example's ID.
If a submission's outcome is unknown, query that original ID with `result` first. If replay
is needed, keep the **same business key, ID, model and exact input**. A new ID creates a new generation
and may incur another charge. Automatic submit retries require backend idempotency.

</details>

## Troubleshooting

### Missing required inputs

Pass the model's required fields when estimating a price or submitting a task. For example:

```bash
akool-mh price bytedance/seedance-v1.5-pro/image-to-video-spicy
```

**Example validation output** — based on this model's FAT Schema, which requires `first_frame`:

```json
{
  "request_id": null,
  "task_uuid": null,
  "error": {
    "code": "invalid_arguments",
    "message": "Missing required fields: first_frame. Provide --first_frame VALUE; see akool-mh price bytedance/seedance-v1.5-pro/image-to-video-spicy --help.",
    "status_code": null,
    "missing_fields": ["first_frame"],
    "field_options": {"first_frame": "--first_frame VALUE"}
  }
}
```

Supply a server-accessible image URL as `--first_frame`, using a real input for your task.
If several fields are missing, the CLI lists all of them. Nested fields include their
paths, such as `settings.steps` or `items[0].url`; the suggested option updates the parent
object/array rather than inventing unsupported dotted flags. CLI-reserved names use `-i`.
Exit code `2` indicates local validation failure; no price or generation request is sent.

### A misspelled model parameter

```bash
akool-mh price example/video-generator \
  --prompt "A slow camera pan across a mountain lake" \
  --duraton 5
```

**Example output** — exit code `2`, no generation submitted:

```json
{
  "request_id": null,
  "task_uuid": null,
  "error": {
    "code": "invalid_arguments",
    "message": "Unknown model input --duraton. Did you mean --duration? Use run MODEL_ID --help.",
    "status_code": null
  }
}
```

Correct the option to `--duration`. To check valid fields and choices, use
`akool-mh run example/video-generator --help`.

| Problem | What to do |
| --- | --- |
| `akool-mh: command not found` | Add `~/.local/bin` to PATH; see [Install](#install) |
| Installer returns a web page | Use the raw GitHub URL above, not a `/blob/` page |
| `Non-JSON Model Hub response` | Check the resolved API root and gateway routing; HTML is not a key-validation result |
| `401` / authentication failed | Check the gateway and key expiry. Sign in again if the connection was revoked. |
| `403` / access denied | Check credential type, model access and IP policy. Use management access for balance and key operations. |
| `409` on key creation | Check the account limit and whether the request ID already belongs to different parameters. |
| `410` on key creation | The key for this request was deleted. Use a new ID only for an intentional replacement. |
| No system keyring | Use a trusted secret store to supply the management key on a headless host. |
| Model missing / `404` | Search with the same key and use the exact returned model ID |
| Invalid input / `400` / `422` | Check required fields, types and choices in model help or Schema |
| `429` / rate limited | Respect the response's retry interval |
| Waiting timed out | Query the same task with `result`; do not create another task |

<details>
<summary><strong>Exit codes, global options and credentials</strong></summary>

| Exit code | Meaning |
| --- | --- |
| `0` | Command succeeded; a submitted task may still be pending |
| `1` | Service, authentication or network error |
| `2` | Invalid arguments, input or configuration |
| `3` | Task failed or was cancelled |
| `4` | Waiting deadline expired |
| `5` | Submission outcome unknown; recover the original ID |
| `130` | Interrupted locally |

| Option | Behavior |
| --- | --- |
| `--json` | Compact JSON output; works before or after the command |
| `--base-url URL` | Override the service URL or gateway prefix; `/api/v1` is appended when absent |
| `--request-timeout SECONDS` | Limit each HTTP operation; default: 90 seconds |
| `--timeout SECONDS` | Limit waiting with `run --wait` or `result --wait`; default: 600 seconds |

Browser login uses `--base-url`, then `AKOOL_MODELHUB_BASE_URL`, then the saved browser root,
then `https://maas.akool.com`. When injecting a management key, explicitly set
`AKOOL_MODELHUB_BASE_URL` for any non-default gateway. The environment management key
takes precedence over a browser session.
Browser session tokens stay in the system keyring. Local settings and any manually entered
business key use `~/.akool/modelhub/config.json`, separate from the main AKOOL CLI's
`~/.akool/config.json`. Keep credentials out of prompts, input JSON and issue reports.

Media inputs must be server-accessible HTTPS URLs. Local paths and `@file` do not upload files.

</details>

## Updates and logout

Update the standalone CLI:

```bash
akool-mh upgrade
```

**Example output** — paths and version depend on your installation:

```json
{
  "updated": true,
  "path": "/Users/alex/.local/bin/akool-mh",
  "message": "Installed akool-mh 0.3.0 at /Users/alex/.local/bin/akool-mh"
}
```

Upgrades preserve credentials. Use `akool-mh upgrade --target-version 0.3.0` to select a
published version. Python package installations update with pip instead of `upgrade`.

To end the local session, run the following command.

```bash
akool-mh logout
```

**Example output:**

```json
{
  "local_credentials_removed": true,
  "environment_key_present": false
}
```

`logout` revokes the saved browser session for the selected API root and removes the
locally saved business key. Environment variables remain in your shell. Clear
`AKOOL_MODELHUB_MANAGE_API_KEY` and `AKOOL_MODELHUB_API_KEY` separately.

To disconnect a single client, remove its connection on the portal's **API Keys** page.
Resetting or revoking the management key invalidates the previous static credential and
all management sessions, including MCP connections. Update your secret store and sign in
again. Existing business keys continue to work under their own policies.

## Command reference

| Command | Purpose |
| --- | --- |
| `login` / `login --api-key` | Approve a browser session or enter an existing business key privately |
| `status` / `logout` | Verify the active credential or end the local session |
| `balance` | Read the account balance with management access |
| `keys options` / `keys list` / `keys show UUID` | Inspect model and pool options, capacity and key details |
| `keys create` / `keys use UUID` | Provision a business key or select one for subsequent commands |
| `keys update UUID` / `keys rename UUID` | Change policy or name |
| `keys enable UUID` / `keys disable UUID` / `keys delete UUID --yes` | Control access or permanently delete a key |
| `models` | Discover models available to your key |
| `schema` | Inspect a model's input/output Schema and examples |
| `price` | Estimate a generation's price without submitting it |
| `run` | Submit a task; add `--wait` for its result |
| `result` | Query or wait for an existing task |
| `history` | List tasks visible to the current business key |
| `upgrade` | Update the standalone CLI from GitHub Releases |

Every command accepts `--help`. Model-specific help requires model discovery access.

## Support and development

[Open an issue](https://github.com/AKOOL-Official/model-hub-cli/issues) with your version,
operating system and error message. Remove credentials and private input before posting.
For application integration, use the [Python SDK](https://github.com/AKOOL-Official/model-hub-sdk-python)
or [TypeScript SDK](https://github.com/AKOOL-Official/model-hub-sdk-typescript).

<details>
<summary><strong>Build from source</strong></summary>

Development requires Python 3.11+ and uv. Before SDK registry publication, obtain its
matching wheel artifact. From this repository's root:

```bash
uv venv
uv pip install --python .venv/bin/python /path/to/akool_modelhub_sdk-0.1.0-py3-none-any.whl . --group dev
.venv/bin/python -m pytest
.venv/bin/ruff check src tests scripts
uv build --out-dir dist
.venv/bin/python scripts/build_binaries.py
```

The build bundles the SDK and runtime, then exercises the CLI against a fake local API.
See [CI.md](CI.md) for CI and [RELEASING.md](RELEASING.md) for native releases.

</details>

## License

[MIT](LICENSE) · Copyright (c) 2026 AKOOL.
