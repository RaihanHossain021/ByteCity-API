"""Night-local balances, reservations, rules and processing history."""
from dataclasses import dataclass, field
from typing import Any
from app.facts.history import History

@dataclass
class Account:
    account_id: str
    customer_id: str
    balance: int
    frozen: bool = False

@dataclass
class Hold:
    account_id: str
    amount: int
    receiver: str | None = None
    open: bool = True

@dataclass
class SessionState:
    session_id: str
    config: dict
    accounts: dict[str, Account]
    ruleset: dict
    history: History = field(default_factory=History)
    holds: dict[int, Hold] = field(default_factory=dict)
    hold_counts: dict[str, int] = field(default_factory=dict)
    confirmed_fraud_payees: set[str] = field(default_factory=set)
    processed: dict = field(default_factory=dict)
    sequencer: Any = None

    @classmethod
    def from_start(cls, event):
        config = event["config"]
        return cls(event["session_id"], config,
                   {a["account_id"]: Account(a["account_id"], a["customer_id"], a["balance"]) for a in config["accounts"]},
                   {"version": config["rules"]["version"], "default": config["rules"]["default"], "rules": []})
