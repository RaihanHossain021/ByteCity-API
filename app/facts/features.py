"""All 49 published features, computed from one registry."""
from dataclasses import asdict, dataclass
from datetime import timedelta
from app.contracts import MISSING
from app.facts.history import get_path, instant, typed_key
from app.validation import OUT

GROUP_KEYS = {"account": "account_id", "customer": "customer.id", "card": "card_id",
              "device": "device_id", "payee": "counterparty.account_id"}

@dataclass(frozen=True)
class Feature:
    measure: str
    of: str | None
    event_types: tuple[str, ...]
    filter: str
    group_by: str
    window_minutes: int | None
    includes_current: bool = False

    @property
    def key(self):
        return GROUP_KEYS[self.group_by]

    def descriptor(self):
        result = asdict(self)
        result["event_types"] = sorted(self.event_types)
        return result

FEATURES = {}

def add(name, measure, types, group, window=None, of=None, filter="none", inclusive=False):
    FEATURES["f." + name] = Feature(measure, of, tuple(types), filter, group, window, inclusive)

add("agents_90m", "distinct", ["MFS_CASHOUT"], "account", 90, "agent_id", inclusive=True)
add("bills_20m", "count", ["BILL_PAY"], "account", 20)
for name, window in [("card_30m",30), ("card_cnt_5m",5), ("card_count_10m",10), ("card_txn_15m",15)]:
    add(name, "count", ["CARD_TXN"], "card", window)
add("card_max_120m", "max_amount", ["CARD_TXN"], "card", 120, "amount", inclusive=True)
add("card_max_30m", "max_amount", ["CARD_TXN"], "card", 30, "amount")
add("cash_count_60m", "count", ["MFS_CASHOUT"], "customer", 60)
add("cash_max_45m", "max_amount", ["MFS_CASHOUT"], "account", 45, "amount")
add("cashouts_10m", "count", ["MFS_CASHOUT"], "account", 10)
add("cp_senders_30m", "distinct", ["TRANSFER"], "payee", 30, "account_id", inclusive=True)
add("cust_amt_60m", "sum_amount", ["TRANSFER","LOGIN"], "customer", 60, "amount")
add("dev_big_60m", "count", ["TRANSFER","MFS_CASHOUT"], "device", 60, filter="amount_gte_10000")
add("dev_fail_30m", "count", ["LOGIN"], "device", 30, filter="login_failed")
add("dev_people_60m", "distinct", ["LOGIN","TRANSFER"], "device", 60, "customer.id")
add("devices_60m", "distinct", ["LOGIN"], "customer", 60, "device_id")
add("failed_25m", "count", ["LOGIN"], "customer", 25, filter="login_failed")
for window in [20,30,45,60]:
    add(f"failed_logins_{window}m", "count", ["LOGIN"], "customer", window, filter="login_failed")
add("last_memo", "latest", ["TRANSFER"], "account", of="memo")
add("last_out_memo", "latest", ["TRANSFER","MFS_CASHOUT"], "account", of="memo")
add("last_reset_method", "latest", ["PASSWORD_RESET"], "customer", of="method")
for suffix, types, group, filt in [
    ("device_change", ["DEVICE_CHANGE"], "customer", "none"),
    ("fail", ["LOGIN"], "customer", "login_failed"),
    ("login", ["LOGIN"], "customer", "login_ok"),
    ("out", OUT, "account", "none"),
    ("reset", ["PASSWORD_RESET"], "customer", "none"),
    ("sim_swap", ["SIM_SWAP"], "customer", "none"),
]:
    add("mins_since_"+suffix, "mins_since", types, group, filter=filt)
add("new_device", "latest", ["DEVICE_CHANGE"], "customer", of="new_device_id")
add("out_cnt_60m", "count", OUT, "account", 60)
for window in [10,15,20,25,30]:
    add(f"out_count_{window}m", "count", OUT, "account", window)
add("out_new_sum_90m", "sum_amount", ["TRANSFER"], "account", 90, "amount", "first_seen_null")
add("out_sum_30m_inc", "sum_amount", OUT, "account", 30, "amount", inclusive=True)
for window in [15,30,60,90]:
    add(f"out_sum_{window}m", "sum_amount", OUT, "account", window, "amount")
add("payers_60m", "distinct", ["TRANSFER"], "payee", 60, "account_id")
add("senders_15m", "distinct", ["TRANSFER"], "payee", 15, "account_id", inclusive=True)
add("senders_to_cp_60m", "distinct", ["TRANSFER"], "payee", 60, "account_id", inclusive=True)
add("small_card_10m", "count", ["CARD_TXN"], "card", 10, filter="amount_lte_100")
add("tr_max_60m", "max_amount", ["TRANSFER"], "account", 60, "amount")

def qualifies(spec, event):
    if event.get("type") not in spec.event_types:
        return False
    if spec.filter == "login_failed":
        return event.get("success") is False
    if spec.filter == "login_ok":
        return event.get("success") is True
    if spec.filter == "amount_gte_10000":
        return type(event.get("amount")) is int and event["amount"] >= 10000
    if spec.filter == "amount_lte_100":
        return type(event.get("amount")) is int and event["amount"] <= 100
    if spec.filter == "first_seen_null":
        return get_path(event, "counterparty.first_seen") is MISSING
    return True

def compute(spec, cur, history):
    key = get_path(cur, spec.key)
    if key is MISSING:
        return MISSING
    now = instant(cur)
    lower = now - timedelta(minutes=spec.window_minutes) if spec.window_minutes is not None else None
    rows = [e for e in history.matching(spec.key, key)
            if qualifies(spec, e) and instant(e) <= now and (lower is None or instant(e) >= lower)]
    if spec.includes_current and qualifies(spec, cur):
        rows.append(cur)
    if spec.measure == "count":
        return len(rows)
    if spec.measure == "distinct":
        return len({typed_key(v) for e in rows if (v := get_path(e, spec.of)) is not MISSING})
    if spec.measure in ("sum_amount", "max_amount"):
        values = [e["amount"] for e in rows if type(e.get("amount")) is int]
        return sum(values) if spec.measure == "sum_amount" else max(values, default=MISSING)
    if not rows:
        return MISSING
    latest = rows[-1]
    if spec.measure == "latest":
        return get_path(latest, spec.of)
    return int((now - instant(latest)).total_seconds() // 60)
