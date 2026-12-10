"""Resolve complete descriptors exactly; undefined features stay missing."""
import json
from app.facts.features import FEATURES
from app.facts.builtins import BUILTINS
from app.compiler.catalogue import EVENT_MEANINGS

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
    if "fact" in condition and type(condition["fact"]) is str:
        name = condition["fact"]
        if name not in BUILTINS and name not in FEATURES and not name.startswith(("event.", "unknown.")):
            # Restore an exact event-field path when the model omitted its prefix.
            name = "event." + name if name in EVENT_MEANINGS else "unknown.feature"
        return dict(condition, fact=name)
    return condition
