"""Resolve complete descriptors exactly; undefined features stay missing."""
import json
from app.facts.features import FEATURES

def descriptor_key(descriptor):
    if not isinstance(descriptor, dict):
        return None
    value = dict(descriptor)
    events = value.get("event_types")
    if not isinstance(events, list) or any(type(t) is not str for t in events):
        return None
    value["event_types"] = sorted(events)
    return json.dumps(value, sort_keys=True, separators=(",", ":"))

LOOKUP = {descriptor_key(spec.descriptor()): name for name,spec in FEATURES.items()}

def resolve(condition):
    if not isinstance(condition, dict):
        raise ValueError("Condition must be an object")
    if set(condition) in ({"all"}, {"any"}):
        group = next(iter(condition))
        if not isinstance(condition[group], list):
            raise ValueError("Condition group must be a list")
        return {group: [resolve(child) for child in condition[group]]}
    if set(condition) == {"not"}:
        return {"not": resolve(condition["not"])}
    if "feature" in condition:
        if set(condition) != {"feature","op","value"}:
            raise ValueError("Invalid feature leaf")
        name = LOOKUP.get(descriptor_key(condition["feature"]), "unknown.feature")
        return {"fact": name, "op": condition["op"], "value": condition["value"]}
    return condition
