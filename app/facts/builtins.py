"""Built-in facts with explicit event applicability."""
from datetime import date
from app.contracts import MISSING
from app.facts.history import get_path, instant
from app.validation import OUT

BUILTINS = {
    "account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new", "counterparty.first_seen_days", "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
}

def compute(name, ctx):
    event, session = ctx.event, ctx.session
    kind = event["type"]
    if name.startswith("counterparty."):
        if kind != "TRANSFER":
            return MISSING
        cp = event["counterparty"]
        if name == "counterparty.is_new":
            return cp["first_seen"] is None
        if name == "counterparty.first_seen_days":
            return (instant(event).date() - date.fromisoformat(cp["first_seen"])).days if cp["first_seen"] is not None else MISSING
        if name == "counterparty.confirmed_fraud":
            return cp["account_id"] in session.confirmed_fraud_payees
        if name == "counterparty.mins_since_beneficiary_add":
            for previous in reversed(session.history.matching("customer.id", event["customer"]["id"])):
                if previous["type"] == "BENEFICIARY_ADD" and get_path(previous, "beneficiary.account_id") == cp["account_id"]:
                    return int((instant(event) - instant(previous)).total_seconds() // 60)
            return MISSING
    if kind not in OUT:
        return MISSING
    if name == "account.balance":
        return session.accounts[event["account_id"]].balance
    if name == "txn.hour":
        return instant(event).hour
    if name == "txn.geo_is_home":
        return event["geo"] == event["customer"]["home_geo"] if kind in ("TRANSFER","MFS_CASHOUT") else MISSING
    if name == "txn.amount_pct_of_monthly_avg":
        return event["amount"] * 100 // max(1, event["customer"]["avg_monthly_out"])
    return MISSING
