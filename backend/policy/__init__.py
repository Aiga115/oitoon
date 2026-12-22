"""The Oitoon rule language. Plain Python: it does not use Django or the database."""
from .checker import check
from .errors import RuleError
from .evaluator import Decision, evaluate, uses
from .parser import parse


def load(text):
    """Read and check rule text. Returns the rules, or raises RuleError."""
    rules = parse(text)
    check(rules)
    return rules


def split(text):
    """Cut a checked text into (name, text of one rule) pairs."""
    rules = load(text)
    lines = text.splitlines(keepends=True)
    starts = [sum(map(len, lines[:r.line - 1])) + r.column - 1 for r in rules]
    ends = starts[1:] + [len(text)]
    return [(r.name, text[a:b].strip()) for r, a, b in zip(rules, starts, ends)]
