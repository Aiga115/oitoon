"""Run checked rules on the facts of one story.

The language has no loops, so walking the tree once always ends.
"""
import operator
from dataclasses import dataclass

from .tree import Fact, Literal, Logic, Not
from .vocabulary import ACTIONS

OPERATORS = {
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "IN": lambda item, items: item in items,
    "CONTAINS": lambda items, item: item in items,
}


@dataclass
class Decision:
    actions: list  # what to do; empty means publish as usual
    winner: str    # the name of the rule that decided, or None
    matched: list  # every rule that was true, for the log


def evaluate(rules, event, facts):
    matched = [r for r in rules if r.event == event and value_of(r.condition, facts)]
    if not matched:
        return Decision([], None, [])
    # Highest priority first, then the strictest action.
    winner = max(matched, key=lambda r: (r.priority, max(ACTIONS[a.name] for a in r.actions)))
    actions = [a.name for a in winner.actions]
    return Decision(actions, winner.name, [r.name for r in matched])


def uses(rules, prefix):
    """Does any rule read a fact that starts with prefix?"""
    def inside(node):
        if isinstance(node, Fact):
            return node.name.startswith(prefix)
        if isinstance(node, Not):
            return inside(node.operand)
        if isinstance(node, Logic):
            return any(inside(part) for part in node.operands)
        return not isinstance(node, Literal) and (inside(node.left) or inside(node.right))
    return any(inside(rule.condition) for rule in rules)


def value_of(node, facts):
    if isinstance(node, Literal):
        return node.value
    if isinstance(node, Fact):
        return facts.get(node.name)
    if isinstance(node, Not):
        return not value_of(node.operand, facts)
    if isinstance(node, Logic):
        results = (value_of(part, facts) for part in node.operands)
        return all(results) if node.operator == "AND" else any(results)

    left, right = value_of(node.left, facts), value_of(node.right, facts)
    if left is None or right is None:  # a missing fact makes the comparison false
        return False
    return OPERATORS[node.operator](left, right)
