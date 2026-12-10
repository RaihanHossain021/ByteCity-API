"""Shared interfaces only; implementations belong to subsequent phases."""

from dataclasses import dataclass, field
from typing import Any, Protocol, TYPE_CHECKING

if TYPE_CHECKING:
    from app.session import SessionState

from app.engine.ast import Condition, Decision, Ruleset


class Missing:
    __slots__ = ()


MISSING = Missing()


@dataclass
class Context:
    event: dict[str, Any]
    session: "SessionState"
    facts: dict[str, Any] = field(default_factory=dict)


RuleResult = tuple[Decision, list[str], list[str], bool, dict[str, Any]]


class FactGetter(Protocol):
    def __call__(self, name: str, ctx: Context) -> Any: ...


class Evaluator(Protocol):
    def __call__(self, cond: Condition, ctx: Context) -> bool: ...


class RuleRunner(Protocol):
    def __call__(self, ruleset: Ruleset, ctx: Context) -> RuleResult: ...
