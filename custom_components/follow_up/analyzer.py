"""Conservative suggestions: ambiguous outcomes require a user-defined check."""

from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from datetime import timedelta
from typing import Any


def as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def seconds(value: Any) -> float:
    """Parse a fixed HA duration; reject templates, negatives and unbounded values."""
    if isinstance(value, timedelta):
        result = value.total_seconds()
    elif isinstance(value, bool):
        raise ValueError("dynamic_duration")
    elif isinstance(value, (int, float)):
        result = float(value)
    elif isinstance(value, dict):
        if set(value) - {"days", "hours", "minutes", "seconds", "milliseconds"}:
            raise ValueError("dynamic_duration")
        result = timedelta(**{k: float(v) for k, v in value.items()}).total_seconds()
    elif isinstance(value, str) and "{{" not in value and "{%" not in value:
        parts = value.split(":")
        if len(parts) != 3:
            raise ValueError("dynamic_duration")
        result = float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
    else:
        raise ValueError("dynamic_duration")
    if not 0 <= result <= 604800:
        raise ValueError("dynamic_duration")
    return result


def fingerprint(config: dict) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode()).hexdigest()


def _literal(value: Any) -> bool:
    return "{{" not in str(value) and "{%" not in str(value)


def infer_checks(action: dict, resolve_entity=None) -> list[dict]:
    """Infer only outcomes with an unambiguous reported state."""
    if (
        "device_id" in action
        and "type" in action
        and "action" not in action
        and "service" not in action
    ):
        entity_id = action.get("entity_id", "")
        if resolve_entity:
            entity_id = resolve_entity(entity_id)
        verb = {"open": "open_cover", "close": "close_cover"}.get(action["type"], action["type"])
        action = {
            "action": f"{action.get('domain', '')}.{verb}",
            "target": {"entity_id": entity_id},
        }
    service = action.get("action", action.get("service", ""))
    if not isinstance(service, str) or not _literal(action):
        return []
    domain, _, verb = service.partition(".")
    target = action.get("target", {})
    data = action.get("data", action.get("service_data", {})) or {}
    if set(target) - {"entity_id"}:
        return []
    entities = as_list(target.get("entity_id", data.get("entity_id")))
    if not entities or any(not isinstance(e, str) or "." not in e or e == "all" for e in entities):
        return []
    expected = None
    if domain in {"light", "switch", "fan", "input_boolean", "humidifier"}:
        expected = {"turn_on": "on", "turn_off": "off"}.get(verb)
        if set(data) - {"entity_id", "transition"}:
            return []
    elif domain == "cover":
        expected = {"open_cover": "open", "close_cover": "closed"}.get(verb)
    elif domain == "lock":
        expected = {"lock": "locked", "unlock": "unlocked"}.get(verb)
    elif (
        domain in {"select", "input_select"}
        and verb == "select_option"
        and isinstance(data.get("option"), str)
    ):
        expected = data["option"]
    elif domain == "climate":
        if verb == "turn_off":
            expected = "off"
        elif verb == "set_hvac_mode" and isinstance(data.get("hvac_mode"), str):
            expected = data["hvac_mode"]
        elif verb == "set_temperature":
            checks = []
            for key, attribute in (
                ("temperature", "temperature"),
                ("target_temp_low", "target_temp_low"),
                ("target_temp_high", "target_temp_high"),
            ):
                value = data.get(key)
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(value)
                ):
                    checks.extend(
                        {
                            "condition": "numeric_state",
                            "entity_id": e,
                            "attribute": attribute,
                            "above": value - 0.0001,
                            "below": value + 0.0001,
                        }
                        for e in entities
                    )
            if "hvac_mode" in data:
                checks.extend(
                    {"condition": "state", "entity_id": e, "state": data["hvac_mode"]}
                    for e in entities
                )
            return checks
    if expected is None:
        return []
    return [{"condition": "state", "entity_id": e, "state": expected} for e in entities]


def _wait_conditions(triggers: Any) -> dict | None:
    conditions = []
    for trigger in as_list(triggers):
        if (
            not isinstance(trigger, dict)
            or trigger.get("trigger", trigger.get("platform")) != "state"
        ):
            return None
        if not trigger.get("to") or not _literal(trigger):
            return None
        for entity in as_list(trigger.get("entity_id")):
            condition = {"condition": "state", "entity_id": entity, "state": trigger["to"]}
            if "attribute" in trigger:
                condition["attribute"] = trigger["attribute"]
            if "for" in trigger:
                try:
                    condition["for"] = {"seconds": seconds(trigger["for"])}
                except ValueError, TypeError:
                    return None
            conditions.append(condition)
    return {"condition": "or", "conditions": conditions} if conditions else None


def suggest(config: dict, defaults: dict, resolve_entity=None) -> dict:
    """Propose the final service action on each statically representable path."""
    guards = deepcopy(as_list(config.get("conditions", config.get("condition"))))
    source_triggers = as_list(config.get("triggers", config.get("trigger")))
    if len(source_triggers) == 1 and (state_guard := _wait_conditions(source_triggers)):
        guards.append(state_guard)
    paths = [
        {
            "guards": guards,
            "delay": 0.0,
            "guard_delay": 0.0,
            "wait": False,
            "last": None,
            "source": "",
            "warnings": [],
            "path_actions": [],
        }
    ]

    def walk(sequence: Any, states: list[dict], prefix: str) -> list[dict]:
        for i, action in enumerate(as_list(sequence)):
            location = f"{prefix}/{i}"
            if not isinstance(action, dict):
                for state in states:
                    state["warnings"].append("unsupported_action")
                continue
            if action.get("enabled") is False:
                continue
            if "choose" in action or "if" in action:
                expanded = []
                for state in states:
                    if "if" in action:
                        branches = [
                            (as_list(action["if"]), action.get("then", []), "then"),
                            (
                                [
                                    {
                                        "condition": "not",
                                        "conditions": [
                                            {
                                                "condition": "and",
                                                "conditions": as_list(action["if"]),
                                            }
                                        ],
                                    }
                                ],
                                action.get("else", []),
                                "else",
                            ),
                        ]
                    else:
                        branches, previous = [], []
                        for j, choice in enumerate(action["choose"]):
                            conds = as_list(choice.get("conditions"))
                            guards = (
                                [
                                    {
                                        "condition": "not",
                                        "conditions": [
                                            {"condition": "or", "conditions": deepcopy(previous)}
                                        ],
                                    }
                                ]
                                if previous
                                else []
                            )
                            branches.append(
                                (guards + conds, choice.get("sequence", []), f"choose/{j}")
                            )
                            previous.append({"condition": "and", "conditions": deepcopy(conds)})
                        branches.append(
                            (
                                [
                                    {
                                        "condition": "not",
                                        "conditions": [{"condition": "or", "conditions": previous}],
                                    }
                                ],
                                action.get("default", []),
                                "default",
                            )
                        )
                    for guards, branch, name in branches:
                        child = deepcopy(state)
                        child["guards"].extend(guards)
                        expanded.extend(walk(branch, [child], f"{location}/{name}"))
                states = expanded
                if len(states) > 64:
                    raise ValueError("too_many_branches")
                continue
            if "sequence" in action:
                states = walk(action["sequence"], states, location)
                continue
            for state in states:
                if "delay" in action:
                    try:
                        duration = seconds(action["delay"])
                        state["delay"] += duration
                        if state["wait"]:
                            state["guard_delay"] += duration
                    except ValueError, TypeError:
                        state["warnings"].append("dynamic_duration")
                elif "wait_for_trigger" in action:
                    wait = _wait_conditions(action["wait_for_trigger"])
                    if wait:
                        state["guards"].append(wait)
                        state["wait"] = True
                        state["guard_delay"] = 0
                    else:
                        state["warnings"].append("unsupported_wait")
                    if action.get("timeout") and action.get("continue_on_timeout", True):
                        state["warnings"].append("ambiguous_timeout")
                elif "wait_template" in action:
                    state["guards"].append(
                        {"condition": "template", "value_template": action["wait_template"]}
                    )
                    state["wait"] = True
                    state["guard_delay"] = 0
                    if action.get("timeout") and action.get("continue_on_timeout", True):
                        state["warnings"].append("ambiguous_timeout")
                elif "condition" in action:
                    state["guards"].append(deepcopy(action))
                elif (
                    "action" in action
                    or "service" in action
                    or ("device_id" in action and "type" in action)
                ):
                    state["last"] = deepcopy(action)
                    state["path_actions"].append(deepcopy(action))
                    state["source"] = location
                elif "stop" in action:
                    state["warnings"].append("stop_path")
                    state["last"] = None
                else:
                    state["warnings"].append("unsupported_action")
                    state["last"] = None
        return states

    paths = walk(config.get("actions", config.get("action", [])), paths, "action")
    checkpoints, warnings = [], []
    for index, state in enumerate(paths):
        action = state["last"]
        warnings.extend(state["warnings"])
        if action is None:
            continue
        checks = infer_checks(action, resolve_entity)
        # Verify the net outcome of each affected entity. Later actions replace
        # earlier states on the same entity (on -> off must only expect off).
        outcomes = {}
        for path_action in state["path_actions"]:
            path_checks = infer_checks(path_action, resolve_entity)
            if not path_checks:
                state["warnings"].append("unsupported_action")
                continue
            for entity_id in {check["entity_id"] for check in path_checks}:
                outcomes[entity_id] = (
                    [check for check in path_checks if check["entity_id"] == entity_id],
                    path_action,
                )
        recovery_actions = []
        if checks:
            checks = [check for entity_checks, _ in outcomes.values() for check in entity_checks]
            for entity_id, (_, outcome_action) in outcomes.items():
                narrowed = deepcopy(outcome_action)
                if "action" in narrowed or "service" in narrowed:
                    # A multi-target earlier action must not overwrite a target
                    # which has a different final outcome later in the path.
                    narrowed["target"] = {"entity_id": entity_id}
                    if isinstance(narrowed.get("data"), dict):
                        narrowed["data"].pop("entity_id", None)
                    if isinstance(narrowed.get("service_data"), dict):
                        narrowed["service_data"].pop("entity_id", None)
                recovery_actions.append(narrowed)
        if not checks:
            state["warnings"].append("custom_check_required")
            warnings.append("custom_check_required")
        transition = action.get("data", {}).get("transition", 0)
        try:
            transition = seconds(transition)
        except ValueError, TypeError:
            transition = 0
            state["warnings"].append("dynamic_duration")
        checkpoints.append(
            {
                "id": f"step-{index + 1}",
                "name": action.get("alias") or state["source"],
                "enabled": bool(checks) and not state["warnings"],
                "source": state["source"],
                "warnings": sorted(set(state["warnings"])),
                "guards": state["guards"],
                "checks": checks,
                "actions": recovery_actions or [action],
                "rollback_actions": state["path_actions"],
                "delay": state["delay"] + transition,
                "guard_delay": state["guard_delay"] + transition,
            }
        )
    return {
        **deepcopy(defaults),
        "enabled": False,
        "source_hash": fingerprint(config),
        "checkpoints": checkpoints,
        "warnings": sorted(set(warnings)),
    }
