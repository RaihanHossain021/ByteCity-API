"""Strict event validation with no state mutation."""
import re
from datetime import date, datetime
from app.errors import ApiError

OUT = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
IN = ("SALARY_CREDIT", "REMITTANCE_IN")
MONEY = OUT + IN
FIELDS = {
    "ANALYST_VERDICT": "ref_seq verdict",
    "BENEFICIARY_ADD": "customer beneficiary",
    "BILL_PAY": "customer account_id amount biller_category",
    "CARD_TXN": "customer account_id amount card_id merchant entry_mode",
    "DEVICE_CHANGE": "customer old_device_id new_device_id",
    "LOGIN": "customer device_id geo success",
    "MFS_CASHOUT": "customer account_id amount agent_id geo",
    "PASSWORD_RESET": "customer device_id method",
    "REMITTANCE_IN": "customer account_id amount source_country",
    "RULES_UPDATE": "rules",
    "SALARY_CREDIT": "customer account_id amount source",
    "SESSION_END": "", "SESSION_START": "config", "SIM_SWAP": "customer",
    "TRANSFER": "customer account_id amount rail device_id geo counterparty",
}
ENUMS = {
    "segment": {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"},
    "age_band": {"18-25", "26-35", "36-45", "46-59", "60+"},
    "rail": {"NPSB", "BEFTN", "RTGS", "INTERNAL"}, "entry_mode": {"ONLINE", "POS"},
    "verdict": {"FRAUD", "LEGIT"},
}
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+06:00\Z")

def required(obj, key, kind, nullable=False):
    if key not in obj or (obj[key] is None and not nullable):
        raise ApiError("MISSING_FIELD")
    value = obj[key]
    if nullable and value is None:
        return value
    if type(value) is not kind or (key in ENUMS and value not in ENUMS[key]):
        raise ApiError("INVALID_FIELD")
    return value

def integer(obj, key, minimum=0):
    value = required(obj, key, int)
    if value < minimum:
        raise ApiError("INVALID_FIELD")
    return value

def timestamp(obj, key):
    value = required(obj, key, str)
    try:
        if not TIMESTAMP.fullmatch(value):
            raise ValueError
        return datetime.fromisoformat(value)
    except ValueError:
        raise ApiError("INVALID_FIELD") from None

def validate(event):
    kind = required(event, "type", str)
    if kind not in FIELDS:
        raise ApiError("UNKNOWN_TYPE")
    required(event, "session_id", str)
    integer(event, "seq", 1)
    if timestamp(event, "received_at") < timestamp(event, "ts"):
        raise ApiError("INVALID_FIELD")
    blocks = {"customer", "counterparty", "beneficiary", "merchant", "config", "rules"}
    for key in FIELDS[kind].split():
        if key in blocks:
            required(event, key, dict)
        elif key in ("amount", "ref_seq"):
            integer(event, key, 1)
        else:
            required(event, key, bool if key == "success" else str)
    if "customer" in FIELDS[kind].split():
        for key in ("id", "segment", "age_band", "home_geo"):
            required(event["customer"], key, str)
        for key in ("account_age_days", "last_active_days", "avg_monthly_out"):
            integer(event["customer"], key)
    if kind in ("TRANSFER", "MFS_CASHOUT") and event.get("memo") is not None and type(event["memo"]) is not str:
        raise ApiError("INVALID_FIELD")
    if kind == "TRANSFER":
        cp = event["counterparty"]
        for key in ("account_id", "bank", "name"):
            required(cp, key, str)
        first = required(cp, "first_seen", str, nullable=True)
        if first is not None:
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", first):
                    raise ValueError
                date.fromisoformat(first)
            except ValueError:
                raise ApiError("INVALID_FIELD") from None
    if kind == "BENEFICIARY_ADD":
        for key in ("account_id", "bank", "name"):
            required(event["beneficiary"], key, str)
    if kind == "CARD_TXN":
        for key in ("id", "category", "country"):
            required(event["merchant"], key, str)
    if kind == "SESSION_START":
        config = event["config"]
        if timestamp(config, "night_end") < timestamp(config, "night_start"):
            raise ApiError("INVALID_FIELD")
        integer(config, "hold_capacity_per_hour")
        integer(config, "gap_timeout_ms", 1)
        accounts = required(config, "accounts", list)
        seen = set()
        for account in accounts:
            if type(account) is not dict:
                raise ApiError("INVALID_FIELD")
            account_id = required(account, "account_id", str)
            required(account, "customer_id", str)
            integer(account, "balance")
            if account_id in seen:
                raise ApiError("INVALID_FIELD")
            seen.add(account_id)
        required(config, "rules", dict)
    return event

def validate_accounts(event, accounts):
    if event["type"] in MONEY:
        if event["account_id"] not in accounts:
            raise ApiError("UNKNOWN_ACCOUNT")
        if event["type"] == "TRANSFER" and event["rail"] == "INTERNAL" and event["counterparty"]["account_id"] not in accounts:
            raise ApiError("UNKNOWN_ACCOUNT")
