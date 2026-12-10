"""Single source of compiler feature descriptors and published fact meanings."""
from app.facts.features import FEATURES
from app.facts.builtins import BUILTINS
from app.validation import ENUMS, FIELDS

BUILTIN_MEANINGS = {
    "account.balance": "available account balance immediately before the money-out event",
    "txn.hour": "Dhaka clock hour, integer 0 through 23",
    "txn.geo_is_home": "whether event geo exactly equals customer home_geo (transfer or MFS cash-out)",
    "txn.amount_pct_of_monthly_avg": "amount times 100 divided by max(1, avg_monthly_out), rounded down",
    "counterparty.is_new": "transfer to a payee this customer has never paid before",
    "counterparty.first_seen_days": "calendar days since this customer first paid the payee; missing if never",
    "counterparty.confirmed_fraud": "analysts have confirmed this payee as fraudulent on an earlier transfer",
    "counterparty.mins_since_beneficiary_add": "whole minutes since this customer last added this payee as beneficiary",
}
EVENT_MEANINGS = {
    "type": "event kind", "amount": "amount of this payment in whole Taka",
    "account_id": "customer's own account", "customer.id": "customer identity",
    "customer.segment": "customer segment", "customer.age_band": "customer age band",
    "customer.account_age_days": "days since account opening", "customer.last_active_days": "days since last activity before tonight",
    "customer.avg_monthly_out": "average monthly outgoing Taka", "customer.home_geo": "customer home city or district",
    "geo": "city or district where event was made", "device_id": "device used", "rail": "transfer rail",
    "memo": "free text customer wrote", "counterparty.account_id": "payee account", "counterparty.bank": "payee bank",
    "counterparty.name": "payee name", "counterparty.first_seen": "first date this customer paid this payee or null",
    "agent_id": "MFS agent", "card_id": "card used", "merchant.id": "merchant identity", "merchant.category": "merchant category",
    "merchant.country": "merchant country", "entry_mode": "card entry mode", "biller_category": "bill category",
    "source": "salary payer", "source_country": "remittance source country", "success": "whether login succeeded",
    "old_device_id": "previous device", "new_device_id": "new device after change", "method": "password reset method",
    "beneficiary.account_id": "saved payee account", "beneficiary.bank": "saved payee bank", "beneficiary.name": "saved payee name",
    "ref_seq": "sequence number analyst verdict refers to", "verdict": "analyst verdict",
}
REASONS = {"ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING", "DORMANT_REACTIVATION", "NONE"}
DECISIONS = {"APPROVE", "HOLD", "DECLINE"}

def catalogue():
    columns = ["measure", "of", "event_types", "filter", "group_by", "window_minutes", "includes_current"]
    return {
        "events": FIELDS,
        "event_fields": {"event."+k: v for k,v in EVENT_MEANINGS.items()},
        "builtins": BUILTIN_MEANINGS,
        "feature_columns": ["keyword"] + columns,
        "features": [[name] + [spec.descriptor()[column] for column in columns] for name,spec in FEATURES.items()],
        "enums": {k: sorted(v) for k,v in ENUMS.items()},
        "reasons": sorted(REASONS),
    }
