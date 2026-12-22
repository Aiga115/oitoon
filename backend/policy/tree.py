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
