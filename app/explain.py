"""Human-readable explanations; never used to make a banking decision."""
import json

def explain(decision, reasons, matched, facts):
    source = "rules " + ", ".join(matched) if matched else "bank policy or ruleset default"
    detail = "; facts: " + json.dumps(facts,ensure_ascii=False,sort_keys=True) if facts else ""
    return f"{decision} by {source} ({', '.join(reasons)}){detail}."
