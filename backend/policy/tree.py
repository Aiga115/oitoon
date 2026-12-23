"""The syntax tree: what a rule looks like after it has been understood."""
from dataclasses import dataclass


@dataclass
class Node:
    line: int
    column: int


@dataclass
class Literal(Node):
    value: object  # a number, a text, or a list of these


@dataclass
class Fact(Node):
    name: str      # for example "story.words"


@dataclass
class Compare(Node):
    operator: str  # == != < <= > >= IN CONTAINS
    left: Node
    right: Node


@dataclass
class Not(Node):
    operand: Node


@dataclass
class Logic(Node):
    operator: str  # AND or OR
    operands: list


@dataclass
class Action(Node):
    name: str


@dataclass
class Rule(Node):
    name: str
    priority: int
    event: str
    condition: Node
    actions: list


def facts_in(node):
    """Every Fact node inside a part of the tree."""
    if isinstance(node, Fact):
        yield node
    elif isinstance(node, Not):
        yield from facts_in(node.operand)
    elif isinstance(node, Logic):
        for part in node.operands:
            yield from facts_in(part)
    elif isinstance(node, Compare):
        yield from facts_in(node.left)
        yield from facts_in(node.right)
