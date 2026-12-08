# Local verification

All development, lint, packaging and tests run locally in Docker. GitHub Actions
are intentionally absent. Home Assistant itself is not built from source.

## Runtime used

- Home Assistant Core **2026.12.1**, official stable container.
- Image digest: `sha256:fabc5f84d03dec802ed41cf744f6b66440d5b02a93ab5760d30e6b18d0abd630`.
- Python 3.14; tests use Home Assistant's real automation, condition, trigger,
  script and storage helpers. No real household devices or production HA server
  are used by the automated tests.

## Reproduce from the project directory in PowerShell

Run the runtime tests with a read-only source mount:

```powershell
docker run --rm -e PYTHONDONTWRITEBYTECODE=1 --mount "type=bind,source=$($PWD.Path),target=/work,readonly" --entrypoint python ghcr.io/home-assistant/home-assistant:2026.12.1 -m unittest discover -s /work/tests -v
```

Lint and formatting checks use the project configuration rather than HA's own
container-level lint configuration. The source mount can remain read-only:

```powershell
docker run --rm -e PYTHONDONTWRITEBYTECODE=1 --mount "type=bind,source=$($PWD.Path),target=/work,readonly" --entrypoint sh ghcr.io/home-assistant/home-assistant:2026.12.1 -c 'python -m pip install --quiet --root-user-action=ignore ruff && ruff check --no-cache --config /work/pyproject.toml /work/custom_components /work/tests && ruff format --check --config /work/pyproject.toml /work/custom_components /work/tests'
```

The frontend is plain browser ES modules; it needs no npm install or bundling:

```powershell
docker run --rm --mount "type=bind,source=$($PWD.Path),target=/work,readonly" --entrypoint sh node:22-alpine -c 'node --input-type=module --check < /work/custom_components/follow_up/frontend/follow-up.js && node --input-type=module --check < /work/custom_components/follow_up/frontend/messages.js'
```

Build the manual installation ZIP and SHA-256 file in the project directory:

```powershell
docker run --rm -e PYTHONDONTWRITEBYTECODE=1 --mount "type=bind,source=$($PWD.Path),target=/work" --entrypoint python ghcr.io/home-assistant/home-assistant:2026.12.1 /work/tests/package.py
```

The package builder parses Python and JSON, includes only the integration's
`.py`, `.js` and `.json` files and the named documentation/license files, and
verifies ZIP integrity. It excludes Git history, tests, credentials, HA storage,
database files, logs, caches and local container configuration.

## Behavior covered

The suite covers PIR state waits and sustained cooldowns; branch guards;
unsupported actions remaining disabled; numeric limits; a successful device
correction followed by verification; no repeat when already correct; no action
while occupied; a fixed failure limit and incident report; reset on retrigger;
respect for disabled automations; restored pending runs; source changes requiring
review; manual HA user changes stopping a run; an independent trigger when the
original automation never starts its actions; notification only after the final
verification fails; recent missed daily clock triggers being caught up once;
and denial of the public management API to non-administrators.

## Browser checks

An isolated local HA installation was created in Docker with test input helpers.
The integration was installed using **Devices & services → Add integration**.
The tests exercised global setup, the Follow Up sidebar, generated PIR controls,
saving altered interval/attempt values, a condition-only inspection, and the
additional automation-list menu item navigating to the selected automation.

A real end-to-end local PIR test deliberately left the original automation in
its state-wait step with the PIR already off. Follow Up detected the missing
light-off result, dispatched one corrective action, confirmed the helper was off,
and recorded the attempt in its incident report. This used HA helpers, not a
physical light or PIR sensor. Test settings were then restored to defaults.

The UI was checked at a 390 × 844 phone viewport: no horizontal page overflow,
native action/condition editors were available, and the condition-only check
worked. Frontend configuration translations are loaded even when entering
directly through the sidebar.

## Still requires testing by the owner

Physical Raspberry Pi/ARM hardware, the phone Companion App itself, real PIR
cooldowns, real lights, mobile push delivery and future HA frontend versions have
not been tested. The isolated browser check does not claim those results.
Official HACS default-catalog inclusion has not been requested. An integration
repository can be used as a HACS custom repository independently of that listing.
