from copy import deepcopy
import pytest
from app.errors import ApiError
from app.validation import validate, validate_accounts, FIELDS

def expect_error(event, code):
    with pytest.raises(ApiError) as exc:
        validate(event)
    assert exc.value.code == code

def test_official_events_are_valid(night0):
    for delivery in night0["deliveries"]:
        assert validate(deepcopy(delivery["event"])) == delivery["event"]

@pytest.mark.parametrize("path,value,code", [
    ("amount", True, "INVALID_FIELD"), ("amount", 0, "INVALID_FIELD"),
    ("amount", "15000", "INVALID_FIELD"), ("seq", False, "INVALID_FIELD"),
    ("type", "BOGUS", "UNKNOWN_TYPE"), ("type", 1, "INVALID_FIELD"),
    ("account_id", None, "MISSING_FIELD"), ("rail", "OTHER", "INVALID_FIELD"),
    ("ts", "2026-13-10T23:20:00+06:00", "INVALID_FIELD"),
    ("ts", "2026-12-10T23:20:00Z", "INVALID_FIELD"),
    ("received_at", "2026-12-10T23:19:00+06:00", "INVALID_FIELD"),
    ("memo", [], "INVALID_FIELD"), ("customer.age_band", "61+", "INVALID_FIELD"),
    ("customer.avg_monthly_out", True, "INVALID_FIELD"),
    ("counterparty.first_seen", "2026-02-30", "INVALID_FIELD"),
    ("counterparty.first_seen", "20261210", "INVALID_FIELD"),
])
def test_strict_fields(transfer, path, value, code):
    obj = transfer
    parts = path.split(".")
    for part in parts[:-1]:
        obj = obj[part]
    obj[parts[-1]] = value
    expect_error(transfer, code)

def test_missing_nullable_key_and_optional_memo(transfer):
    del transfer["counterparty"]["first_seen"]
    expect_error(transfer, "MISSING_FIELD")
    transfer["counterparty"]["first_seen"] = None
    transfer.pop("memo", None)
    validate(transfer)
    transfer["memo"] = None
    transfer["extra"] = {"ignored": True}
    validate(transfer)

def test_all_event_types_and_required_fields(start, transfer):
    extras = dict(transfer, beneficiary={"account_id":"X","bank":"B","name":"N"},
                  merchant={"id":"M","category":"GROCERY","country":"BD"},
                  ref_seq=1, verdict="FRAUD", biller_category="ELECTRICITY", card_id="K", entry_mode="ONLINE",
                  old_device_id="D0", new_device_id="D1", success=False, agent_id="AG",
                  method="SMS_OTP", source_country="BD", source="Employer",
                  config=start["config"], rules=start["config"]["rules"])
    for kind, fields in FIELDS.items():
        event = deepcopy(extras)
        event["type"] = kind
        validate(event)
        for field in fields.split():
            broken = deepcopy(event)
            broken.pop(field)
            expect_error(broken, "MISSING_FIELD")

def test_account_checks(transfer, session):
    validate_accounts(transfer, session.accounts)
    transfer["account_id"] = "missing"
    with pytest.raises(ApiError, match="UNKNOWN_ACCOUNT"):
        validate_accounts(transfer, session.accounts)
    transfer["account_id"] = "A-113"
    transfer["rail"] = "INTERNAL"
    with pytest.raises(ApiError, match="UNKNOWN_ACCOUNT"):
        validate_accounts(transfer, session.accounts)

@pytest.mark.parametrize("key,value", [("gap_timeout_ms",0), ("hold_capacity_per_hour",-1), ("accounts",[None])])
def test_config_checks(start,key,value):
    start["config"][key] = value
    expect_error(start,"INVALID_FIELD")
