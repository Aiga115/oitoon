"""Step 2: build the syntax tree (a recursive-descent parser).

There is one method for each line of the grammar in docs/rule-language.md.
"""
from .errors import RuleError
from .tokenizer import tokenize
from .tree import Action, Compare, Fact, Literal, Logic, Not, Rule

COMPARISONS = {"==", "!=", "<", "<=", ">", ">=", "IN", "CONTAINS"}
MAX_DEPTH = 20  # how many brackets and NOTs may be inside each other


def parse(text):
    return Parser(tokenize(text)).policy()


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.depth = 0

    # Helpers

    @property
    def next(self):
        """The token we are looking at."""
        return self.tokens[self.position]

    def take(self):
        token = self.next
        self.position += 1
        return token

    def accept(self, value):
        """Take the next token only if it is this keyword or symbol."""
        if self.next.kind in (value, "SYMBOL") and self.next.value == value:
            return self.take()
        return None

    def expect(self, value):
        return self.accept(value) or self.fail(f"'{value}'")

    def expect_kind(self, kind, what):
        if self.next.kind != kind:
            self.fail(what)
        return self.take()

    def fail(self, expected):
        token = self.next
        found = "the end of the text" if token.kind == "END" else f"'{token.value}'"
        raise RuleError(f"expected {expected} but found {found}", token.line, token.column)

    # Grammar

    def policy(self):
        rules = [self.rule()]
        while self.next.kind != "END":
            rules.append(self.rule())
        return rules

    def rule(self):
        start = self.expect("RULE")
        name = self.expect_kind("WORD", "a rule name").value
        self.expect("PRIORITY")
        if not isinstance(self.next.value, int):
            self.fail("a whole number")
        priority = self.take().value
        self.expect("ON")
        event = self.expect_kind("WORD", "an event such as story.publish").value
        self.expect("WHEN")
        condition = self.either()
        self.expect("THEN")
        actions = [self.action()]
        while self.accept(","):
            actions.append(self.action())
        return Rule(start.line, start.column, name, priority, event, condition, actions)

    def action(self):
        token = self.expect_kind("WORD", "an action such as HIDE")
        return Action(token.line, token.column, token.value)

    def either(self):
        return self.chain("OR", self.both)

    def both(self):
        return self.chain("AND", self.negation)

    def chain(self, operator, part):
        """part (operator part)*, kept as one flat list so long rules stay shallow."""
        operands = [part()]
        while self.accept(operator):
            operands.append(part())
        if len(operands) == 1:
            return operands[0]
        first = operands[0]
        return Logic(first.line, first.column, operator, operands)

    def negation(self):
        token = self.accept("NOT")
        if token:
            return Not(token.line, token.column, self.nested(self.negation))
        return self.comparison()

    def comparison(self):
        left = self.value()
        token = self.next
        if token.kind in ("SYMBOL", "IN", "CONTAINS") and token.value in COMPARISONS:
            self.take()
            return Compare(token.line, token.column, token.value, left, self.value())
        return left

    def value(self):
        token = self.next
        if token.kind in ("NUMBER", "STRING"):
            self.take()
            return Literal(token.line, token.column, token.value)
        if token.kind == "WORD":
            self.take()
            return Fact(token.line, token.column, token.value)
        if self.accept("("):
            inside = self.nested(self.either)
            self.expect(")")
            return inside
        if self.accept("["):
            return self.list_of_values(token)
        self.fail("a fact, a number, a text, '(' or '['")

    def list_of_values(self, start):
        items = []
        while True:
            if self.next.kind not in ("NUMBER", "STRING"):
                self.fail("a number or a text")
            items.append(self.take().value)
            if not self.accept(","):
                break
        self.expect("]")
        return Literal(start.line, start.column, items)

    def nested(self, part):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise RuleError("too many brackets or NOTs inside each other", self.next.line, self.next.column)
        result = part()
        self.depth -= 1
        return result
