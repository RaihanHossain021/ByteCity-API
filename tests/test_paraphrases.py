"""Comparison helper tests; live translation is checked by scripts/compile_check.py."""
from copy import deepcopy
from scripts.compile_check import matches


def test_equivalent_group_order_and_singleton_groups():
    a={"fact":"event.amount","op":"gte","value":1}
    b={"fact":"event.rail","op":"eq","value":"RTGS"}
    expected={"when":{"all":[a,b]},"then":{"decision":"HOLD","reason":"NONE","freeze":False},"stop":False}
    actual=deepcopy(expected)
    actual["when"]={"all":[{"all":[b]},a]}
    assert matches(actual,expected)
    actual["when"]={"any":[a,b]}
    assert not matches(actual,expected)
