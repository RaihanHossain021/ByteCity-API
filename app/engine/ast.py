"""Shared compiled AST contract from BUILD_PLAN.md; runtime checking is Phase 1."""

from typing import Any, Literal, TypedDict

Decision = Literal["APPROVE", "HOLD", "DECLINE"]
Operator = Literal["eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"]


class Leaf(TypedDict):
    fact: str
    op: Operator
    value: Any


class All(TypedDict):
    all: list["Condition"]


class AnyOf(TypedDict):
    any: list["Condition"]


Not = TypedDict("Not", {"not": "Condition"})
Condition = Leaf | All | AnyOf | Not


class Outcome(TypedDict):
    decision: Decision
    reason: str
    freeze: bool


class CompiledRule(TypedDict):
    id: str
    priority: int
    enabled: bool
    when: Condition
    then: Outcome
    stop: bool


class DefaultOutcome(TypedDict):
    decision: Decision
    reason: str


class Ruleset(TypedDict):
    version: str
    rules: list[CompiledRule]
    default: DefaultOutcome
