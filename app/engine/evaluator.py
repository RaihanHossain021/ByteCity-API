"""Two-valued AST evaluation with strict JSON types and missing semantics."""
import unicodedata
from app.contracts import MISSING
from app.facts import get_fact

def equal(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(equal(x,y) for x,y in zip(a,b))
    return a == b

def leaf(fact, op, value):
    if op == "is_missing":
        return fact is MISSING or fact is None
    if fact is MISSING or fact is None:
        return False
    if op in ("eq", "neq"):
        if type(fact) is not type(value):
            return False
        result = equal(fact, value)
        return result if op == "eq" else not result
    if op in ("gt", "gte", "lt", "lte"):
        if type(fact) is not int or type(value) is not int:
            return False
        return {"gt": fact > value, "gte": fact >= value, "lt": fact < value, "lte": fact <= value}[op]
    if op in ("in", "not_in"):
        if type(value) is not list:
            return False
        found = any(equal(fact, item) for item in value)
        return found if op == "in" else not found
    if op == "contains_any":
        if type(fact) is not str or type(value) is not list or any(type(x) is not str for x in value):
            return False
        normalized = unicodedata.normalize("NFC", fact).lower()
        return any(unicodedata.normalize("NFC", part).lower() in normalized for part in value)
    return False

def evaluate(cond, ctx):
    if "all" in cond:
        return all(evaluate(child, ctx) for child in cond["all"])
    if "any" in cond:
        return any(evaluate(child, ctx) for child in cond["any"])
    if "not" in cond:
        return not evaluate(cond["not"], ctx)
    return leaf(get_fact(cond["fact"], ctx), cond["op"], cond.get("value"))
