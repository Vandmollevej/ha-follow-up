# Follow Up

**Version 0.1.2 — local test release.**

The main screen now shows readable device outcomes and two choices:
**Complete the action** (default) or **Bring back state — roll back**.
Only interval, attempt limit and notification preference are prominent;
native editors and technical paths are under **Adjust this follow-up**.
Existing saved rules are preserved; generated path names are presented using
device names automatically. Trigger conditions receive the source trigger list.

Rollback captures supported targets before the original automation starts,
persists that snapshot and uses Home Assistant's state reproduction services.
It verifies device feedback afterwards; a successful service call alone never
counts as a successful rollback. A new trigger or a manual change cancels the
old run. Commands already sent to a device cannot be recalled.
Missing historical snapshots (including missed triggers during downtime) never
cause a guessed restore. Irreversible actions, dynamic targets and unsupported
paths reject rollback configuration explicitly. Reversible targets include
lights, switches, input booleans, fans, covers, climate devices, locks and selectors.
Restoring physical states does not undo external effects such as a door having
been opened, a notification delivered or an irreversible device operation.

An independent Home Assistant custom integration, installed on the Home Assistant
host (including Raspberry Pi), used from a browser or the HA Companion App.
It is not a phone app or a Supervisor add-on.

Development and testing take place locally. No GitHub Actions are used.

Are you tired of automations not completing the full flow or not running at all?
Follow Up adds a separate verification layer and configurable recovery, with
conditions and actions edited using Home Assistant's own automation components.

## Installation

[Open Follow Up in your Home Assistant — HACS / Marketplace](https://my.home-assistant.io/redirect/hacs_repository/?owner=Vandmollevej&repository=ha-follow-up&category=integration)

Open this link on your phone. The My Home Assistant page may ask for your own HA
address the first time, then opens this custom repository inside HA. Download the
integration there; if necessary, show beta/pre-release versions to select
`v0.1.2-test.1`. Restart Home Assistant Core, then select **Settings → Devices &
services → Add integration → Follow Up** and reload the HA app/browser.

The ZIP under GitHub Releases is an alternative for manual installation. A ZIP
download does not open or install an integration in Home Assistant automatically.
For manual installation, copy `custom_components/follow_up` from that ZIP into
your HA configuration directory, then perform the same restart and setup above.

The integration appears in the sidebar and adds **Follow up** to an automation's
three-dot menu in the automation list and editor.

For detailed Raspberry Pi installation and testing from your phone, see
[the Danish installation guide](INSTALL_DA.md).

The link uses this repository as an **Integration** custom repository. HACS'
default-catalog inclusion is a separate publication process;
this repository does not claim that inclusion or start a submission automatically.

## Behavior

- Each selected automation has editable follow-ups, with expected-result
  conditions, recovery guards and recovery actions. Enabling monitoring is explicit.
- The generator proposes the final action for each affected entity on a representable branch, including
  fixed delays, ordinary state waits, state-duration cooldowns and conditional branches.
  It does not modify the original automation.
  Repeated actions on the same entity expect only that entity's final state, so
  a light turned on and then off never has contradictory expected states.
  Existing saved plans retain their checks until explicitly regenerated.
- By default: verify every 120 seconds, at most 60 recovery attempts, then notify
  if the final verification still fails. A successful verification stops that follow-up.
  Global defaults are configured under Devices & services; each automation can override them.
- A new trigger cancels the previous generation. Recovery does not rerun the
  entire original automation, avoiding a loop which repeatedly turns a lamp on.
- Guard conditions must still hold. A PIR `off` condition and its cooldown remain
  prerequisites for a suggested light-off recovery. Delays following the wait remain enforced.
- Plans, deadlines, attempts and incident reports are stored locally in HA storage.
  Pending rounds are restored after a Core restart. No external service or AI is used.
- Independent trigger listeners can detect a trigger even when the original
  automation does not start its actions. On startup, simple daily clock triggers
  missed within the retry window can be caught up. Disabled automations are respected.
- Reports contain outcomes, action paths/checkpoint IDs, attempt history and error
  classes. Original action payloads and trigger variables are not copied into incident reports.
  Records are retained for 30 days by default, capped at the most recent 500 reports.
- Optional persistent notifications and `notify.mobile_app_…` delivery link to
  the automation's Follow Up page. Reports are available there under Incident reports.
- Changing the source automation pauses its saved follow-ups until you review
  and save them again. A read-only condition check runs no recovery actions.

## Automatic inference and explicit checks

Automatic expected-state suggestions cover explicit-entity on/off actions for
lights, switches, fans, input booleans and humidifiers; cover open/close; lock/unlock;
select/input-select options; and climate mode or target-temperature actions.
Common device actions can resolve their HA entity-registry IDs before proposing a check.
The original action remains the recovery action.

Anything whose result is not safely inferable — e.g. toggles, notifications,
scenes, dynamic targets, loops, parallel scripts, complex waits or ambiguous
timeouts — requires an explicit expected-result condition and timing. Such
suggestions are disabled drafts. You can add arbitrary HA conditions/actions;
the integration does not pretend it can infer the physical success of every service.

The current release verifies configured checkpoints; it does not instrument every
instruction inside every possible script or replace Home Assistant's own traces.
The owner's [original proposed description](PRODUCT-TEXT.md) is preserved separately.

## Practical limits

Version 0.1.1 fixes missing automation-menu entries on Material menus and the
older button menu as well as supporting the newer dropdown menu. The frontend
module URL has a new version to avoid reusing 0.1.0 from the browser/app cache.
If the integration is already configured, update it in HACS/Marketplace, restart
Core, and fully reopen/reload the HA app. Do not add a second integration entry.

The automation menus and HA's visual action components have no stable public
extension contract. The menu hook is deliberately isolated and version-sensitive.
The standalone Follow Up sidebar is the fallback if a future HA update changes it.
Tested against **Home Assistant Core 2026.12.1**; minimum version 2026.12.1.

An independent monitor still uses HA's trigger framework. Historical events which
HA never received, arbitrary schedules missed while HA was offline, and all
sensor-internal cooldown bugs cannot be reconstructed universally. State-based
guards and saved pending rounds handle the common motion-light case.

An optimistic reported device state is not physical proof. Manual-stop detection
requires HA user context; physical wall-switch changes may not provide that context.
Commands already dispatched to hardware cannot be withdrawn. Recovery actions
should be safe to repeat and must finish within 60 seconds; long action sequences
should be split into bounded checkpoints. Older HA versions and physical devices
have not been certified by this test release.

## Development

All source and package files live together in the approved desktop project.
Run checks in local Docker; see [TESTING.md](TESTING.md). No builds, tests or
automatic workflows run on GitHub.
