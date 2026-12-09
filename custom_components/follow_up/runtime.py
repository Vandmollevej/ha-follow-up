"""Persistent, generation-scoped verification and bounded recovery."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from copy import deepcopy
from datetime import datetime, timedelta
from uuid import uuid4

from homeassistant.components import automation, persistent_notification
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_STATE_CHANGED
from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import condition, trigger
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import rollback
from .analyzer import as_list, fingerprint, suggest
from .const import DEFAULTS, DOMAIN, TERMINAL

LOGGER = logging.getLogger(__name__)


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "as_dict"):
        return _jsonable(value.as_dict())
    if isinstance(value, datetime):
        return value.isoformat()
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    return str(value)


def validate_settings(value):
    result = {**DEFAULTS, **value}
    if result["on_failure"] not in {"repeat", "restore"}:
        raise ValueError("invalid_on_failure")
    for key, low, high in (
        ("interval", 5, 86400),
        ("attempts", 1, 1000),
        ("retention_days", 1, 365),
        ("settle_seconds", 1, 300),
    ):
        number = result[key]
        if (
            isinstance(number, bool)
            or not isinstance(number, (int, float))
            or not low <= number <= high
            or int(number) != number
        ):
            raise ValueError(f"invalid_{key}")
        result[key] = int(number)
    for key in ("notify", "stop_on_manual", "watch_triggers"):
        if not isinstance(result[key], bool):
            raise ValueError(f"invalid_{key}")
    action = result.get("notify_action", "")
    if not isinstance(action, str) or (action and not re.fullmatch(r"notify\.[a-z0-9_]+", action)):
        raise ValueError("invalid_notify_action")
    return result


class FollowUpManager:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.defaults = validate_settings(dict(entry.options))
        self.store = Store(hass, 1, DOMAIN)
        self.data = {"plans": {}, "runs": {}, "incidents": []}
        self.unsubs = []
        self.trigger_unsubs = []
        self.compiled = {}
        self.scripts = {}
        self.lock = asyncio.Lock()
        self.closed = False
        self.last_arm = {}
        self.arm_locks = {}
        self.rollback_targets = {}
        self.restore_tasks = {}

    def entities(self):
        component = self.hass.data.get(automation.DATA_COMPONENT)
        return list(component.entities) if component else []

    def entity(self, entity_id):
        return next((e for e in self.entities() if e.entity_id == entity_id), None)

    def config(self, entity_id):
        entity = self.entity(entity_id)
        return deepcopy(entity.raw_config) if entity and entity.raw_config else None

    def snapshot(self):
        return _jsonable(
            {
                **self.data,
                "defaults": self.defaults,
                "automations": [
                    {
                        "entity_id": e.entity_id,
                        "id": e.unique_id,
                        "name": e.name,
                        "triggers": (e.raw_config or {}).get(
                            "triggers", (e.raw_config or {}).get("trigger", [])
                        ),
                    }
                    for e in self.entities()
                ],
            }
        )

    def changed(self):
        if not self.closed:
            self.store.async_delay_save(lambda: self.data, 1)

    async def start(self):
        saved = await self.store.async_load()
        if saved:
            self.data = {key: saved.get(key, default) for key, default in self.data.items()}
        self.unsubs.extend(
            [
                self.hass.bus.async_listen("automation_triggered", self._automation_started),
                self.hass.bus.async_listen("automation_reloaded", self._automations_reloaded),
                self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._state_changed),
                async_track_time_interval(self.hass, self.tick, timedelta(seconds=1)),
            ]
        )
        if self.hass.is_running:
            await self.refresh()
            await self.catch_up()
        else:
            self.unsubs.append(
                self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, self._started)
            )

    async def _started(self, _event):
        await self.refresh()
        await self.catch_up()

    async def close(self):
        self.closed = True
        for task in self.restore_tasks.values():
            task.cancel()
        if self.restore_tasks:
            await asyncio.gather(*self.restore_tasks.values(), return_exceptions=True)
        for unsub in self.unsubs + self.trigger_unsubs:
            unsub()
        self.unsubs.clear()
        self.trigger_unsubs.clear()
        for script in list(self.scripts.values()):
            await script.async_stop()
        await self.store.async_save(self.data)

    async def compile_conditions(self, conditions):
        configs = [
            await condition.async_validate_condition_config(self.hass, cv.CONDITION_SCHEMA(c))
            for c in as_list(conditions)
        ]
        return await condition.async_conditions_from_config(self.hass, configs, LOGGER, "Follow Up")

    async def validate_plan(self, entity_id, plan):
        config = self.config(entity_id)
        if not config:
            raise ValueError("automation_not_found")
        plan = validate_settings(deepcopy(plan))
        if not isinstance(plan.get("enabled"), bool):
            raise ValueError("invalid_enabled")
        checkpoints = plan.get("checkpoints")
        if not isinstance(checkpoints, list) or not 1 <= len(checkpoints) <= 32:
            raise ValueError("invalid_checkpoint_count")
        ids = set()
        for checkpoint in checkpoints:
            checkpoint_id = checkpoint.get("id")
            if (
                not isinstance(checkpoint_id, str)
                or checkpoint_id in ids
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", checkpoint_id)
            ):
                raise ValueError("invalid_checkpoint_id")
            ids.add(checkpoint_id)
            if not isinstance(checkpoint.get("enabled"), bool):
                raise ValueError("invalid_checkpoint_enabled")
            for key in ("delay", "guard_delay"):
                value = checkpoint.get(key, 0)
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not 0 <= value <= 604800
                ):
                    raise ValueError("invalid_delay")
                checkpoint[key] = float(value)
            if checkpoint["enabled"] and (
                not checkpoint.get("checks") or not checkpoint.get("actions")
            ):
                raise ValueError("check_and_action_required")
            await self.compile_conditions(checkpoint.get("guards", []))
            await self.compile_conditions(checkpoint.get("checks", []))
            if checkpoint.get("actions"):
                await async_validate_actions_config(
                    self.hass, cv.SCRIPT_SCHEMA(checkpoint["actions"])
                )
        if plan["enabled"] and not any(c["enabled"] for c in checkpoints):
            raise ValueError("enabled_checkpoint_required")
        if plan["on_failure"] == "restore":
            self.restore_targets(entity_id, plan)
        plan["source_hash"] = fingerprint(config)
        plan.pop("needs_review", None)
        plan.pop("review_error", None)
        return plan

    async def save_plan(self, entity_id, plan):
        plan = await self.validate_plan(entity_id, plan)
        await self.cancel(entity_id, "settings_changed")
        self.data["plans"][entity_id] = plan
        await self.store.async_save(self.data)
        await self.refresh()

    async def delete_plan(self, entity_id):
        await self.cancel(entity_id, "removed")
        self.data["plans"].pop(entity_id, None)
        await self.store.async_save(self.data)
        await self.refresh()

    async def refresh(self):
        for unsub in self.trigger_unsubs:
            unsub()
        self.trigger_unsubs.clear()
        self.compiled.clear()
        self.rollback_targets.clear()
        for entity_id, plan in self.data["plans"].items():
            config = self.config(entity_id)
            if not config or fingerprint(config) != plan.get("source_hash"):
                plan["needs_review"] = True
                await self.cancel(entity_id, "configuration_changed")
                continue
            if not plan.get("enabled"):
                continue
            try:
                if plan.get("on_failure") == "restore":
                    self.rollback_targets[entity_id] = self.restore_targets(entity_id, plan)
                top = await self.compile_conditions(
                    config.get("conditions", config.get("condition", []))
                )
                for checkpoint in plan["checkpoints"]:
                    if checkpoint["enabled"]:
                        self.compiled[(entity_id, checkpoint["id"])] = (
                            await self.compile_conditions(checkpoint.get("guards", [])),
                            await self.compile_conditions(checkpoint["checks"]),
                            await async_validate_actions_config(
                                self.hass, cv.SCRIPT_SCHEMA(checkpoint["actions"])
                            ),
                        )
                if plan.get("watch_triggers"):
                    configs = await trigger.async_validate_trigger_config(
                        self.hass,
                        cv.TRIGGER_SCHEMA(as_list(config.get("triggers", config.get("trigger")))),
                    )

                    async def observed(variables, context=None, *, target=entity_id, check=top):
                        if self.hass.states.is_state(target, "on"):
                            if check(variables):
                                await self.arm(target, variables, context, observed=True)
                            else:
                                await self.cancel(target, "trigger_conditions_false")

                    unsub = await trigger.async_initialize_triggers(
                        self.hass,
                        configs,
                        observed,
                        DOMAIN,
                        entity_id,
                        lambda level, message, *args, **kwargs: LOGGER.log(level, message, *args),
                        variables={"this": self.hass.states.get(entity_id)},
                    )
                    if unsub:
                        self.trigger_unsubs.append(unsub)
                    elif configs:
                        raise ValueError("trigger_attach_failed")
            except Exception as err:  # Isolation: one invalid automation cannot stop other plans.
                plan["needs_review"] = True
                plan["review_error"] = type(err).__name__
                await self.cancel(entity_id, "validation_failed")
                LOGGER.warning("Follow Up could not attach %s (%s)", entity_id, type(err).__name__)
        self.changed()

    async def _automations_reloaded(self, _event):
        await self.refresh()

    def restore_targets(self, entity_id, plan):
        # Derive from the original automation, never trust submitted undo targets.
        proposed = self.proposal(entity_id)["checkpoints"]

        def resolve(value):
            return er.async_validate_entity_id(er.async_get(self.hass), value)

        result = {}
        for checkpoint in plan["checkpoints"]:
            if not checkpoint.get("enabled"):
                continue
            original = next((c for c in proposed if c["source"] == checkpoint.get("source")), None)
            if not original or original.get("warnings"):
                raise ValueError("rollback_unavailable")
            result[checkpoint["id"]] = rollback.targets(original["rollback_actions"], resolve)
        return result

    def capture_before(self, entity_id):
        return {
            key: rollback.capture(self.hass, targets)
            for key, targets in self.rollback_targets.get(entity_id, {}).items()
        }

    @callback
    def _automation_started(self, event):
        entity_id = event.data.get("entity_id")
        if entity_id in self.data["plans"]:
            # Synchronous bus callback: capture before the action script executes.
            before = self.capture_before(entity_id)
            self.hass.async_create_task(
                self.arm(entity_id, {}, event.context, observed=False, before=before)
            )

    async def arm(
        self, entity_id, variables=None, context=None, *, observed=False, started=None, before=None
    ):
        if before is None:
            # Catch-up runs cannot reconstruct states from before an outage.
            before = self.capture_before(entity_id) if started is None else {}
        async with self.arm_locks.setdefault(entity_id, asyncio.Lock()):
            plan = self.data["plans"].get(entity_id)
            if (
                not plan
                or not plan.get("enabled")
                or plan.get("needs_review")
                or not self.hass.states.is_state(entity_id, "on")
            ):
                return
            # The independent trigger and the real automation describe the same event.
            # Keep the independent trigger's variables, but always reset on a new trigger.
            previous = self.last_arm.get(entity_id)
            if previous and previous[1] != observed and time.monotonic() - previous[0] < 0.5:
                if observed:
                    for run in self.data["runs"].values():
                        if run["entity_id"] == entity_id and run["status"] not in TERMINAL:
                            run["variables"] = _jsonable(variables or {})
                else:
                    for run in self.data["runs"].values():
                        if run["entity_id"] == entity_id and run["status"] not in TERMINAL:
                            run["before"] = before.get(run["checkpoint_id"], [])
                self.last_arm.pop(entity_id, None)
                self.changed()
                return
            await self.cancel(entity_id, "retriggered")
            self.last_arm[entity_id] = (time.monotonic(), observed)
            now = started if started is not None else time.time()
            generation = uuid4().hex
            for checkpoint in plan["checkpoints"]:
                if not checkpoint.get("enabled"):
                    continue
                key = f"{entity_id}/{checkpoint['id']}"
                self.data["runs"][key] = {
                    "id": generation,
                    "entity_id": entity_id,
                    "checkpoint_id": checkpoint["id"],
                    "status": "waiting",
                    "started": now,
                    "ready_since": None,
                    "next_check": now + checkpoint.get("delay", 0) + plan["interval"],
                    "attempts": 0,
                    "variables": _jsonable(variables or {}),
                    "context_id": context.id if context else None,
                    "recovery_context": None,
                    "last_error": None,
                    "history": [],
                    "before": before.get(checkpoint["id"], []),
                }
            await self.store.async_save(self.data)

    async def cancel(self, entity_id, reason):
        for key, run in list(self.data["runs"].items()):
            if run["entity_id"] != entity_id or run["status"] in TERMINAL:
                continue
            run["status"] = "cancelled"
            run["reason"] = reason
            run["finished"] = time.time()
            if script := self.scripts.get(key):
                await script.async_stop()
            if task := self.restore_tasks.get(key):
                task.cancel()
        self.changed()

    async def _state_changed(self, event):
        entity_id = event.data.get("entity_id")
        new = event.data.get("new_state")
        if entity_id in self.data["plans"] and (not new or new.state != "on"):
            await self.cancel(entity_id, "automation_disabled")
            return
        if not new or not event.context.user_id:
            return
        for run in list(self.data["runs"].values()):
            if run["status"] in TERMINAL:
                continue
            plan = self.data["plans"].get(run["entity_id"], {})
            if not plan.get("stop_on_manual"):
                continue
            if event.context.id in {
                run.get("context_id"),
                run.get("recovery_context"),
            } or event.context.parent_id in {run.get("context_id"), run.get("recovery_context")} - {
                None
            }:
                continue
            checkpoint = next(
                (c for c in plan.get("checkpoints", []) if c["id"] == run["checkpoint_id"]), {}
            )
            referenced = set()
            for check in checkpoint.get("checks", []):
                referenced.update(condition.async_extract_entities(check))
            if entity_id in referenced:
                await self.cancel(run["entity_id"], "manual_change")

    def _current(self, key, run):
        return (
            not self.closed and self.data["runs"].get(key) is run and run["status"] not in TERMINAL
        )

    async def tick(self, _now=None):
        if self.closed or not self.hass.is_running or self.lock.locked():
            return
        async with self.lock:
            before = deepcopy(self.data)
            now = time.time()
            for key, run in list(self.data["runs"].items()):
                if not self._current(key, run):
                    continue
                try:
                    await self._check_run(key, run, now)
                except Exception as err:
                    run["last_error"] = type(err).__name__
                    await self.finish(run, "failed", "verification_error")
                    LOGGER.warning(
                        "Follow Up verification failed for %s (%s)",
                        run["entity_id"],
                        type(err).__name__,
                    )
            cutoff = now - self.defaults["retention_days"] * 86400
            self.data["incidents"] = [i for i in self.data["incidents"] if i["time"] >= cutoff][
                -500:
            ]
            if self.data != before:
                await self.store.async_save(self.data)

    async def _check_run(self, key, run, now):
        plan = self.data["plans"].get(run["entity_id"])
        if (
            not plan
            or not plan.get("enabled")
            or plan.get("needs_review")
            or not self.hass.states.is_state(run["entity_id"], "on")
        ):
            await self.cancel(run["entity_id"], "disabled")
            return
        compiled = self.compiled.get((run["entity_id"], run["checkpoint_id"]))
        if not compiled:
            return
        guards, checks, actions = compiled
        checkpoint = next(c for c in plan["checkpoints"] if c["id"] == run["checkpoint_id"])
        restoring = run.get("restoring", False)
        if not restoring and not guards(run["variables"]):
            run["ready_since"] = None
            run["status"] = "waiting"
            return
        if run["ready_since"] is None:
            run["ready_since"] = now
            run["next_check"] = max(run["next_check"], now + checkpoint.get("guard_delay", 0))
        if now < run["next_check"]:
            return
        confirmed = (
            rollback.matches(self.hass, run.get("before", []))
            if restoring
            else checks(run["variables"])
        )
        if confirmed:
            run.setdefault("history", []).append(
                {"time": now, "result": "expected_state", "attempt": run["attempts"]}
            )
            await self.finish(run, "succeeded", "rolled_back" if restoring else "expected_state")
            return
        if run["status"] == "verifying":
            if run["attempts"] >= plan["attempts"]:
                await self.finish(run, "failed", "attempts_exhausted")
                return
            run["status"] = "waiting"
            run["next_check"] = run["last_attempt"] + plan["interval"]
            return
        if run["attempts"] >= plan["attempts"]:
            await self.finish(run, "failed", "attempts_exhausted")
            return
        if not self._current(key, run):
            return
        if plan.get("on_failure") == "restore":
            if not run.get("before"):
                await self.finish(run, "failed", "rollback_snapshot_missing")
                return
            run["restoring"] = True
        run["attempts"] += 1
        run["last_attempt"] = now
        run["status"] = "verifying"
        run["next_check"] = now + plan["settle_seconds"]
        context = Context(parent_id=run.get("context_id"))
        run["recovery_context"] = context.id
        run.setdefault("history", []).append(
            {
                "time": now,
                "result": "rollback_attempt" if run.get("restoring") else "recovery_attempt",
                "attempt": run["attempts"],
            }
        )
        # Persist before side effects: a restart must not replay an unrecorded attempt.
        await self.store.async_save(self.data)
        if not self._current(key, run):
            return
        if run.get("restoring"):
            task = self.hass.async_create_task(rollback.restore(self.hass, run["before"], context))
            self.restore_tasks[key] = task
            try:
                await asyncio.wait_for(task, timeout=60)
            except (HomeAssistantError, TimeoutError) as err:
                run["last_error"] = type(err).__name__
            except asyncio.CancelledError:
                if self._current(key, run):
                    raise
            finally:
                self.restore_tasks.pop(key, None)
            if self._current(key, run):
                run["next_check"] = max(run["next_check"], time.time() + plan["settle_seconds"])
            self.changed()
            return
        script = Script(
            self.hass,
            actions,
            f"Follow Up {run['entity_id']}",
            DOMAIN,
            script_mode="single",
            logger=LOGGER,
            log_exceptions=False,
        )
        self.scripts[key] = script
        try:
            await asyncio.wait_for(script.async_run(run["variables"], context), timeout=60)
        except (HomeAssistantError, TimeoutError) as err:
            run["last_error"] = type(err).__name__
            run["history"].append(
                {
                    "time": time.time(),
                    "result": "action_error",
                    "attempt": run["attempts"],
                    "error": type(err).__name__,
                }
            )
        finally:
            self.scripts.pop(key, None)
        if self._current(key, run):
            run["next_check"] = max(run["next_check"], time.time() + plan["settle_seconds"])
            self.changed()

    async def finish(self, run, status, reason):
        run["status"], run["reason"], run["finished"] = status, reason, time.time()
        incident = {
            k: run.get(k)
            for k in ("entity_id", "checkpoint_id", "status", "reason", "attempts", "last_error")
        }
        incident["time"] = run["finished"]
        incident["history"] = deepcopy(run.get("history", []))
        self.data["incidents"].append(incident)
        self.changed()
        plan = self.data["plans"].get(run["entity_id"], {})
        if status != "failed" or not plan.get("notify"):
            return
        entity = self.hass.states.get(run["entity_id"])
        name = entity.name if entity else run["entity_id"]
        danish = getattr(self.hass.config, "language", "en").startswith("da")
        report_url = f"/follow-up?automation={run['entity_id']}"
        message = (
            f"{name}: Målet blev ikke bekræftet. [Åbn hændelsesrapporten]({report_url})."
            if danish
            else f"{name}: The expected outcome was not confirmed. [Open the incident report]({report_url})."
        )
        persistent_notification.async_create(
            self.hass,
            message,
            title=f"Follow Up: {name}",
            notification_id=f"follow_up_{run['entity_id']}_{run['checkpoint_id']}",
        )
        if action := plan.get("notify_action"):
            domain, service = action.split(".", 1)
            try:
                await self.hass.services.async_call(
                    domain,
                    service,
                    {
                        "title": f"Follow Up: {name}",
                        "message": message,
                        "data": {"url": report_url, "clickAction": report_url},
                    },
                    blocking=True,
                )
            except HomeAssistantError:
                LOGGER.warning("Follow Up mobile notification was not delivered")

    async def catch_up(self):
        """Recover ordinary daily time triggers missed during a short HA outage.

        Other trigger types need a persisted run or a user-defined condition;
        historical events which HA never received cannot be reconstructed.
        """
        now = dt_util.now()
        for entity_id, plan in self.data["plans"].items():
            if (
                not plan.get("enabled")
                or not plan.get("watch_triggers")
                or plan.get("needs_review")
            ):
                continue
            config = self.config(entity_id) or {}
            top = await self.compile_conditions(
                config.get("conditions", config.get("condition", []))
            )
            for item in as_list(config.get("triggers", config.get("trigger"))):
                if (
                    not isinstance(item, dict)
                    or item.get("trigger", item.get("platform")) != "time"
                ):
                    continue
                if item.get("weekday"):
                    continue
                for at in as_list(item.get("at")):
                    if not isinstance(at, str) or not re.fullmatch(r"\d\d:\d\d(?::\d\d)?", at):
                        continue
                    clock = dt_util.parse_time(at)
                    if clock is None:
                        continue
                    expected = now.replace(
                        hour=clock.hour, minute=clock.minute, second=clock.second, microsecond=0
                    )
                    lag = (now - expected).total_seconds()
                    if not 0 <= lag <= plan["interval"] * plan["attempts"]:
                        continue
                    runs = [r for r in self.data["runs"].values() if r["entity_id"] == entity_id]
                    if any(r["started"] >= expected.timestamp() for r in runs):
                        continue
                    variables = {
                        "trigger": {
                            "platform": "time",
                            "id": item.get("id", "0"),
                            "now": now.isoformat(),
                        }
                    }
                    if top(variables):
                        await self.arm(entity_id, variables, started=expected.timestamp())

    def proposal(self, entity_id):
        config = self.config(entity_id)
        if not config:
            raise ValueError("automation_not_found")

        def resolve_entity(entity_id):
            try:
                return er.async_validate_entity_id(er.async_get(self.hass), entity_id)
            except Exception:
                return entity_id

        return suggest(config, self.defaults, resolve_entity)
