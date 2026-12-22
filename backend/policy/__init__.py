"""The Oitoon rule language. Plain Python: it does not use Django or the database."""
from .checker import check
from .errors import RuleError
from .evaluator import Decision, evaluate
from .parser import parse


def load(text):
    """Read and check rule text. Returns the rules, or raises RuleError."""
    rules = parse(text)
    check(rules)
    return rules
