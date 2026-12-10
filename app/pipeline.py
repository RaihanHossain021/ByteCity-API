"""Ledger and rule pipeline. Called only by a night's serialized processor."""
from copy import deepcopy
from app.compiler.cache import CompilationFailed
from app.contracts import Context
from app.engine.combine import run_rules
from app.errors import ack, error
from app.explain import explain
from app.session import Hold
from app.validation import IN, MONEY

class Pipeline:
    def __init__(self, compiler):
        self.compiler = compiler

    async def process(self, session, event):
        kind = event["type"]
        if kind in ("SESSION_START","RULES_UPDATE"):
            incoming = event["config"]["rules"] if kind == "SESSION_START" else event["rules"]
            try:
                compiled = await self.compiler.compile_ruleset(incoming)
            except CompilationFailed:
                response = error("COMPILATION_FAILED")
            else:
                session.ruleset = compiled
                response = (200,ack())
        elif kind == "ANALYST_VERDICT":
            self.verdict(session,event)
            response = (200,ack())
        elif kind in MONEY:
            response = (200,self.money(session,event))
        else:
            response = (200,ack())
        session.history.append(event)
        session.processed[event["seq"]] = deepcopy((event,response))
        return response

    def verdict(self, session, event):
        previous = session.processed.get(event["ref_seq"])
        if previous is None:
            return
        original, response = previous
        if event["verdict"] == "FRAUD" and original["type"] == "TRANSFER":
            session.confirmed_fraud_payees.add(original["counterparty"]["account_id"])
        hold = session.holds.get(event["ref_seq"])
        if hold is None or not hold.open or response[1].get("decision") != "HOLD":
            return
        if event["verdict"] == "FRAUD":
            session.accounts[hold.account_id].balance += hold.amount
        elif hold.receiver is not None:
            session.accounts[hold.receiver].balance += hold.amount
        hold.open = False

    def money(self, session, event):
        account = session.accounts[event["account_id"]]
        amount = event["amount"]
        actions, matched, facts = [], [], None
        if event["type"] in IN:
            decision, reasons = "APPROVE", ["NONE"]
            account.balance += amount
        elif account.frozen:
            decision, reasons = "DECLINE", ["ACCOUNT_FROZEN"]
        elif account.balance < amount:
            decision, reasons = "DECLINE", ["INSUFFICIENT_FUNDS"]
        else:
            decision,reasons,matched,freeze,facts = run_rules(session.ruleset,Context(event,session))
            hour = event["ts"][:13]
            if decision == "HOLD" and session.hold_counts.get(hour,0) >= session.config["hold_capacity_per_hour"]:
                decision,reasons = "APPROVE",["HOLD_CAPACITY_EXCEEDED"]
            receiver = event["counterparty"]["account_id"] if event["type"] == "TRANSFER" and event["rail"] == "INTERNAL" else None
            if decision == "DECLINE" and freeze:
                account.frozen = True
                actions = [{"type":"FREEZE","account_id":event["account_id"]}]
            elif decision == "APPROVE":
                account.balance -= amount
                if receiver is not None:
                    session.accounts[receiver].balance += amount
            elif decision == "HOLD":
                account.balance -= amount
                session.holds[event["seq"]] = Hold(event["account_id"],amount,receiver)
                session.hold_counts[hour] = session.hold_counts.get(hour,0) + 1
        body = dict(decision=decision,reason_codes=reasons,matched_rules=matched,actions=actions,balance_after=account.balance)
        if facts is not None:
            body["facts"] = facts
        body["explanation"] = explain(decision,reasons,matched,facts)
        return body
