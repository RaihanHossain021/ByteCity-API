from copy import deepcopy

import pytest

from app.compiler.cache import Compiler, CompilationFailed
from app.contracts import Context
from app.engine.combine import run_rules
from app.pipeline import Pipeline
from app.session import Account


def rule(id="R", decision="HOLD", reason="ACCOUNT_TAKEOVER", freeze=False, stop=False, priority=10, when=None, enabled=True):
    return dict(id=id,priority=priority,enabled=enabled,when=when or {"all":[]},
                then=dict(decision=decision,reason=reason,freeze=freeze),stop=stop)


def set_rules(session, *rules, default="APPROVE"):
    session.ruleset = {"version":"V", "default":{"decision":default,"reason":"NONE"}, "rules":list(rules)}


def pipeline():
    async def unused(text):
        raise AssertionError("Unexpected compile")
    return Pipeline(Compiler(unused))


async def test_hold_release_capture_and_internal_credit(session,transfer):
    session.accounts["A2"] = Account("A2","C2",100)
    transfer.update(rail="INTERNAL",amount=15000,seq=2)
    transfer["counterparty"]["account_id"] = "A2"
    set_rules(session,rule())
    p = pipeline()
    assert (await p.process(session,transfer))[1]["balance_after"] == 65000
    assert session.accounts["A2"].balance == 100
    verdict = dict(transfer,type="ANALYST_VERDICT",seq=3,ref_seq=2,verdict="FRAUD")
    await p.process(session,verdict)
    assert session.accounts["A-113"].balance == 80000
    assert "A2" in session.confirmed_fraud_payees
    await p.process(session,dict(verdict,seq=4,verdict="LEGIT"))
    assert session.accounts["A2"].balance == 100
    await p.process(session,dict(transfer,seq=5))
    await p.process(session,dict(verdict,seq=6,ref_seq=5,verdict="LEGIT"))
    assert session.accounts["A2"].balance == 15100
    assert session.accounts["A-113"].balance == 65000
    await p.process(session,dict(verdict,seq=7,ref_seq=5,verdict="FRAUD"))
    assert session.accounts["A-113"].balance == 65000


async def test_capacity_does_not_return_after_release_and_resets_next_hour(session,transfer):
    session.config["hold_capacity_per_hour"] = 1
    set_rules(session,rule())
    p=pipeline()
    await p.process(session,dict(transfer,seq=2))
    await p.process(session,dict(transfer,type="ANALYST_VERDICT",seq=3,ref_seq=2,verdict="FRAUD"))
    body=(await p.process(session,dict(transfer,seq=4)))[1]
    assert body["decision"] == "APPROVE"
    assert body["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert body["matched_rules"] == ["R"]
    assert body["balance_after"] == 65000
    assert (await p.process(session,dict(transfer,seq=5,ts="2026-12-11T00:00:00+06:00")))[1]["decision"] == "HOLD"


async def test_freeze_precedes_funds_and_credits_still_work(session,transfer):
    set_rules(session,rule(decision="DECLINE",freeze=True))
    p=pipeline()
    body=(await p.process(session,dict(transfer,seq=2)))[1]
    assert body["actions"] == [{"type":"FREEZE","account_id":"A-113"}]
    assert body["balance_after"] == 80000
    body=(await p.process(session,dict(transfer,seq=3,amount=90000)))[1]
    assert body["reason_codes"] == ["ACCOUNT_FROZEN"]
    assert "facts" not in body
    body=(await p.process(session,dict(transfer,seq=4,type="SALARY_CREDIT",amount=20000)))[1]
    assert body["balance_after"] == 100000
    assert body["decision"] == "APPROVE"
    assert "facts" not in body
    await p.process(session,dict(transfer,type="ANALYST_VERDICT",seq=5,ref_seq=3,verdict="FRAUD"))
    assert "X-771" in session.confirmed_fraud_payees
    assert len(session.history.events) == 4


async def test_insufficient_funds_bypasses_rules_but_is_in_history(session,transfer):
    set_rules(session,rule(decision="DECLINE",freeze=True))
    body=(await pipeline().process(session,dict(transfer,amount=80001)))[1]
    assert body["reason_codes"] == ["INSUFFICIENT_FUNDS"]
    assert body["matched_rules"] == [] and body["actions"] == []
    assert not session.accounts["A-113"].frozen
    assert len(session.history.events) == 1


async def test_approved_internal_transfer_and_self_transfer(session,transfer):
    session.accounts["A2"]=Account("A2","C2",0)
    set_rules(session)
    transfer["rail"]="INTERNAL"
    transfer["counterparty"]["account_id"]="A2"
    await pipeline().process(session,transfer)
    assert session.accounts["A-113"].balance == 65000
    assert session.accounts["A2"].balance == 15000
    transfer["counterparty"]["account_id"]="A-113"
    await pipeline().process(session,dict(transfer,seq=7))
    assert session.accounts["A-113"].balance == 65000


def test_rule_order_severity_reasons_stop_and_all_enabled_facts(session,transfer):
    set_rules(session,
              rule("Z",decision="APPROVE",reason="NONE",priority=10),
              rule("A",decision="HOLD",priority=10),
              rule("B",decision="DECLINE",freeze=True,priority=20,stop=True),
              rule("C",when={"fact":"f.card_count_10m","op":"is_missing","value":None},priority=30),
              rule("D",when={"fact":"f.failed_logins_20m","op":"gte","value":1},enabled=False))
    decision,reasons,matched,freeze,facts=run_rules(session.ruleset,Context(transfer,session))
    assert decision == "DECLINE" and freeze
    assert matched == ["A","Z","B"]
    assert reasons == ["ACCOUNT_TAKEOVER"]
    assert facts == {"f.card_count_10m":None}


def test_default_and_disabled_rules(session,transfer):
    set_rules(session,rule(when={"any":[]}),default="HOLD")
    assert run_rules(session.ruleset,Context(transfer,session)) == ("HOLD",["NONE"],[],False,{})


async def test_failed_rules_update_preserves_previous_rules(session,transfer):
    set_rules(session,rule())
    before=deepcopy(session.ruleset)
    async def fail(text):
        raise ValueError("invalid output")
    compiler=Compiler(fail)
    p=Pipeline(compiler)
    update=dict(transfer,type="RULES_UPDATE",rules={"version":"bad","default":{"decision":"DECLINE","reason":"NONE"},
                "rules":[{"id":"bad","priority":1,"enabled":True,"text":"bad"}]})
    assert await p.process(session,update) == (422,{"error":"COMPILATION_FAILED"})
    assert session.ruleset == before
    assert session.history.events[-1]["type"] == "RULES_UPDATE"
    await compiler.close()
