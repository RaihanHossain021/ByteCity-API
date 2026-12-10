from copy import deepcopy
from datetime import datetime, timedelta
import pytest
from app.contracts import Context, MISSING
from app.facts import get_fact
from app.facts.features import FEATURES
from app.facts.history import History

def make(kind, minute, **fields):
    return dict(type=kind, ts=f"2026-12-10T22:{minute:02}:00+06:00", customer={"id":"C1"}, **fields)

@pytest.fixture
def history(session):
    rows = [
        make("TRANSFER",0,account_id="A1", device_id="D1", amount=100,counterparty={"account_id":"X1","first_seen":None},memo="old"),
        make("LOGIN",5,device_id="D1",success=False),
        make("MFS_CASHOUT",10,account_id="A1",amount=10000,agent_id="AG1"),
        make("CARD_TXN",15,account_id="A1",card_id="K1",amount=50),
        make("PASSWORD_RESET",20,device_id="D1",method="SMS_OTP"),
        make("DEVICE_CHANGE",25,new_device_id="D2"),
        make("SIM_SWAP",30),
        make("BENEFICIARY_ADD",35,beneficiary={"account_id":"X1"}),
        dict(make("TRANSFER",40,account_id="A2",device_id="D1",amount=20000,counterparty={"account_id":"X1","first_seen":None}), customer={"id":"C2"}),
        make("LOGIN",45,device_id="D2",success=True),
        make("TRANSFER",50,account_id="A1",device_id="D1",amount=1000,counterparty={"account_id":"X1","first_seen":None},memo="latest"),
        make("CARD_TXN",55,account_id="A1",card_id="K1",amount=500),
    ]
    for row in rows:
        session.history.append(row)
    return session.history

def test_every_feature_against_known_history(session,history):
    current = dict(type="TRANSFER",ts="2026-12-10T23:00:00+06:00",customer={"id":"C1"},
                   account_id="A1",device_id="D1",amount=15000,counterparty={"account_id":"X1","first_seen":None})
    expected = {
        "agents_90m":1, "bills_20m":0, "cash_count_60m":1, "cash_max_45m":None, "cashouts_10m":0,
        "cp_senders_30m":2, "cust_amt_60m":1100, "dev_big_60m":1, "dev_fail_30m":0,
        "dev_people_60m":2, "devices_60m":2, "failed_25m":0,
        "failed_logins_20m":0,"failed_logins_30m":0,"failed_logins_45m":0,"failed_logins_60m":1,
        "last_memo":"latest","last_out_memo":"latest","last_reset_method":"SMS_OTP",
        "mins_since_device_change":35,"mins_since_fail":55,"mins_since_login":15,"mins_since_out":5,
        "mins_since_reset":40,"mins_since_sim_swap":30,"new_device":"D2","out_cnt_60m":5,
        "out_count_10m":2,"out_count_15m":2,"out_count_20m":2,"out_count_25m":2,"out_count_30m":2,
        "out_new_sum_90m":1100,"out_sum_30m_inc":16500,
        "out_sum_15m":1500,"out_sum_30m":1500,"out_sum_60m":11650,"out_sum_90m":11650,
        "payers_60m":2,"senders_15m":1,"senders_to_cp_60m":2,"tr_max_60m":1000,
    }
    card_expected = {"card_30m":1,"card_cnt_5m":1,"card_count_10m":1,"card_max_120m":500,
                     "card_max_30m":500,"card_txn_15m":1,"small_card_10m":0}
    assert set("f."+n for n in expected.keys() | card_expected.keys()) == set(FEATURES)
    ctx = Context(current,session)
    for name,value in expected.items():
        assert get_fact("f."+name,ctx) == (MISSING if value is None else value), name
    for name,value in card_expected.items():
        assert get_fact("f."+name,ctx) is MISSING
    current = dict(current,type="CARD_TXN",card_id="K1",amount=75)
    current.pop("device_id")
    ctx = Context(current,session)
    for name,value in card_expected.items():
        assert get_fact("f."+name,ctx) == value,name
    assert get_fact("f.dev_big_60m",ctx) is MISSING

def test_window_edges_current_inclusion_and_missing_keys(session,transfer):
    current = dict(transfer,ts="2026-12-10T23:20:00+06:00",amount=100)
    for seconds in (601,600,1):
        event = dict(current,ts=(datetime.fromisoformat(current["ts"])-timedelta(seconds=seconds)).isoformat(),amount=10)
        session.history.append(event)
    ctx=Context(current,session)
    assert get_fact("f.out_count_10m",ctx) == 2
    assert get_fact("f.out_sum_30m_inc",ctx) == 130
    assert get_fact("f.out_count_45m",ctx) is MISSING
    assert get_fact("f.failed_logins_25m",ctx) is MISSING
    assert get_fact("f.card_count_10m",ctx) is MISSING

def test_latest_null_does_not_fall_back(session,transfer):
    session.history.append(dict(transfer,memo="old"))
    session.history.append(dict(transfer,memo=None))
    assert get_fact("f.last_memo",Context(transfer,session)) is MISSING

def test_builtins_and_beneficiary_matching(session,transfer):
    transfer["customer"]["avg_monthly_out"]=0
    transfer["counterparty"]["first_seen"]="2026-12-09"
    session.history.append(dict(type="BENEFICIARY_ADD",ts="2026-12-10T23:18:59+06:00",
                                customer=transfer["customer"],beneficiary={"account_id":"X-771"}))
    session.confirmed_fraud_payees.add("X-771")
    ctx=Context(transfer,session)
    expected={"account.balance":80000,"txn.hour":23,"txn.geo_is_home":False,
              "txn.amount_pct_of_monthly_avg":1500000,"counterparty.is_new":False,
              "counterparty.first_seen_days":1,"counterparty.confirmed_fraud":True,
              "counterparty.mins_since_beneficiary_add":1}
    for name,value in expected.items():
        assert get_fact(name,ctx) == value,name
    card=dict(transfer,type="CARD_TXN")
    assert get_fact("txn.geo_is_home",Context(card,session)) is MISSING
    assert get_fact("counterparty.is_new",Context(card,session)) is MISSING

def test_fact_exception_is_missing(session,transfer):
    transfer["ts"]="invalid"
    assert get_fact("txn.hour",Context(transfer,session)) is MISSING
