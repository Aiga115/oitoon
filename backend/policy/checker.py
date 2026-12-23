"""Refuse rules that are well written but make no sense."""
from .errors import RuleError
from .tree import Compare, Fact, Literal, Logic, Not, facts_in
from .vocabulary import ACTIONS, EVENTS, FACTS, NUMBER, NUMBER_LIST, ONLY_IN, TEXT, TEXT_LIST, YES_NO

LIST_OF = {NUMBER: NUMBER_LIST, TEXT: TEXT_LIST}


def check(rules):
    names = set()
    for rule in rules:
        if rule.name in names:
            fail(rule, f"there is already a rule called {rule.name}")
        names.add(rule.name)
        if rule.event not in EVENTS:
            fail(rule, f"unknown event {rule.event}")
        for action in rule.actions:
            if action.name not in ACTIONS:
                fail(action, f"unknown action {action.name}")
        require(rule.condition, YES_NO)
        for fact in facts_in(rule.condition):
            if rule.event not in ONLY_IN.get(fact.name, EVENTS):
                fail(fact, f"a {rule.event} rule cannot read {fact.name}")


def require(node, expected):
    found = type_of(node)
    if found != expected:
        fail(node, f"expected a {expected} here, not a {found}")


def type_of(node):
    """The type of a part of the tree. It also checks the parts inside it."""
    if isinstance(node, Literal):
        return literal_type(node)
    if isinstance(node, Fact):
        if node.name not in FACTS:
            fail(node, f"unknown fact {node.name}")
        return FACTS[node.name]
    if isinstance(node, Not):
        require(node.operand, YES_NO)
    elif isinstance(node, Logic):
        for operand in node.operands:
            require(operand, YES_NO)
    elif isinstance(node, Compare):
        check_comparison(node)
    return YES_NO


def literal_type(node):
    if isinstance(node.value, str):
        return TEXT
    if not isinstance(node.value, list):
        return NUMBER
    kinds = {TEXT if isinstance(item, str) else NUMBER for item in node.value}
    if len(kinds) > 1:
        fail(node, "a list cannot mix numbers and texts")
    return LIST_OF[kinds.pop()]


def check_comparison(node):
    left, right = type_of(node.left), type_of(node.right)
    if node.operator == "IN":
        ok = LIST_OF.get(left) == right
    elif node.operator == "CONTAINS":
        ok = LIST_OF.get(right) == left
    elif node.operator in ("==", "!="):
        ok = left == right and left in (NUMBER, TEXT)
    else:  # < <= > >=
        ok = left == right == NUMBER
    if not ok:
        fail(node, f"'{node.operator}' cannot compare a {left} with a {right}")


def fail(node, message):
    raise RuleError(message, node.line, node.column)
