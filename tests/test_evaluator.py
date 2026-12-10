import pytest
from app.contracts import MISSING, Context
from app.engine.evaluator import leaf, evaluate

@pytest.mark.parametrize("fact,op,value,expected", [
    (True,"eq",1,False),(True,"neq",1,False),("7000","eq",7000,False),
    ("Cash","eq","cash",False),("", "eq","",True),
    (4,"gte",4,True),(4,"gt",4,False),(4,"lte",4,True),(4,"lt",4,False),
    (True,"gt",0,False),(4,"gt",True,False),
    (1,"in",[True,"1"],False),(1,"not_in",[True,"1"],True),
    (1,"in",[],False),(1,"not_in",[],True),
    ("CAFÉ","contains_any",["cafe\u0301"],True),("Straße","contains_any",["STRASSE"],False),
    ("anything","contains_any",[""],True),("","contains_any",[],False),
    (42,"contains_any",["4"],False),("text","contains_any",[1],False),
    (2**40,"gt",2**32,True),
])
def test_operator_truth_table(fact,op,value,expected):
    assert leaf(fact,op,value) is expected

@pytest.mark.parametrize("fact",[MISSING,None])
@pytest.mark.parametrize("op",["eq","neq","gt","gte","lt","lte","in","not_in","contains_any"])
def test_every_operator_is_false_on_missing(fact,op):
    assert leaf(fact,op,[]) is False
    assert leaf(fact,"is_missing",None) is True

def test_negation_empty_groups_and_event_paths(session):
    ctx = Context({"memo":"","items":[1]},session)
    assert evaluate({"not":{"fact":"unknown.risk","op":"neq","value":1}},ctx)
    assert evaluate({"all":[]},ctx)
    assert not evaluate({"any":[]},ctx)
    assert evaluate({"fact":"event.memo","op":"eq","value":""},ctx)
    assert evaluate({"fact":"event.items.0","op":"is_missing","value":None},ctx)
