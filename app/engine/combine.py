"""Ordered rule combination and complete enabled-rule fact reporting."""
from app.contracts import MISSING
from app.engine.evaluator import evaluate
from app.facts import get_fact
from app.facts.builtins import BUILTINS
from app.facts.features import FEATURES

SEVERITY = {"APPROVE":0, "HOLD":1, "DECLINE":2}

def referenced_facts(condition):
    if "fact" in condition:
        yield condition["fact"]
    elif "not" in condition:
        yield from referenced_facts(condition["not"])
    else:
        for child in condition.get("all",condition.get("any",[])):
            yield from referenced_facts(child)

def run_rules(ruleset, ctx, decision_policy="severity", reason_policy="unique_non_none"):
    enabled = sorted((r for r in ruleset["rules"] if r["enabled"]),key=lambda r:(r["priority"],r["id"]))
    facts = {}
    for rule in enabled:
        for name in referenced_facts(rule["when"]):
            if name in BUILTINS or name in FEATURES:
                value = get_fact(name,ctx)
                facts[name] = None if value is MISSING else value
    matched = []
    for rule in enabled:
        if evaluate(rule["when"],ctx):
            matched.append(rule)
            if rule["stop"]:
                break
    if not matched:
        return ruleset["default"]["decision"], [ruleset["default"]["reason"]], [], False, facts
    if decision_policy == "severity":
        decision = max((r["then"]["decision"] for r in matched),key=SEVERITY.__getitem__)
    elif decision_policy in ("first","last"):
        decision = matched[0 if decision_policy == "first" else -1]["then"]["decision"]
    else:
        raise ValueError("Unknown decision policy")
    if reason_policy == "unique_non_none":
        reasons = list(dict.fromkeys(r["then"]["reason"] for r in matched if r["then"]["reason"] != "NONE")) or ["NONE"]
    elif reason_policy == "all":
        reasons = [r["then"]["reason"] for r in matched]
    else:
        raise ValueError("Unknown reason policy")
    freeze = decision == "DECLINE" and any(r["then"]["decision"] == "DECLINE" and r["then"].get("freeze",False) for r in matched)
    return decision,reasons,[r["id"] for r in matched],freeze,facts
