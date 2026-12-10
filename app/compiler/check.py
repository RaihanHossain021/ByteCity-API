"""Validate compiled AST before it can enter the live ruleset."""
from app.compiler.catalogue import DECISIONS, REASONS

OPS = {"eq","neq","gt","gte","lt","lte","in","not_in","contains_any","is_missing"}

def json_value(value):
    if value is None or type(value) in (str, bool, int):
        return True
    if isinstance(value, list):
        return all(json_value(v) for v in value)
    if isinstance(value, dict):
        return all(type(k) is str and json_value(v) for k,v in value.items())
    return False

def condition(value, depth=0):
    if depth > 8 or type(value) is not dict:
        raise ValueError("Invalid condition nesting")
    if set(value) in ({"all"}, {"any"}):
        children = value[next(iter(value))]
        if type(children) is not list:
            raise ValueError("Group children must be a list")
        for child in children:
            condition(child, depth+1)
        return
    if set(value) == {"not"}:
        condition(value["not"], depth+1)
        return
    if set(value) != {"fact","op","value"} or type(value["fact"]) is not str or type(value["op"]) is not str or value["op"] not in OPS:
        raise ValueError("Invalid leaf")
    op, literal = value["op"], value["value"]
    if not json_value(literal):
        raise ValueError("Literal must be strict JSON with integer numbers")
    if op in {"gt","gte","lt","lte"} and type(literal) is not int:
        raise ValueError("Numeric comparison requires integer")
    if op in {"in","not_in","contains_any"} and type(literal) is not list:
        raise ValueError("List operator requires list")
    if op == "contains_any" and any(type(item) is not str for item in literal):
        raise ValueError("contains_any requires strings")

def check(compiled):
    if type(compiled) is not dict or set(compiled) != {"when","then","stop"}:
        raise ValueError("Compiled text must have exactly when, then and stop")
    condition(compiled["when"])
    outcome = compiled["then"]
    if type(outcome) is not dict or set(outcome) != {"decision","reason","freeze"}:
        raise ValueError("Invalid outcome")
    if type(outcome["decision"]) is not str or outcome["decision"] not in DECISIONS:
        raise ValueError("Invalid decision")
    if type(outcome["reason"]) is not str or outcome["reason"] not in REASONS:
        raise ValueError("Invalid reason")
    if type(outcome["freeze"]) is not bool or (outcome["freeze"] and outcome["decision"] != "DECLINE"):
        raise ValueError("Only DECLINE may freeze")
    if type(compiled["stop"]) is not bool:
        raise ValueError("stop must be boolean")
    return compiled
