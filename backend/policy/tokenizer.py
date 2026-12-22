"""Step 1: split the rule text into words (tokens)."""
import re
from dataclasses import dataclass

from .errors import RuleError

MAX_LENGTH = 10_000

KEYWORDS = {"RULE", "PRIORITY", "ON", "WHEN", "THEN", "AND", "OR", "NOT", "IN", "CONTAINS"}

# The order matters: the first pattern that matches is used.
PATTERNS = [
    ("SPACE", r"[ \t\r]+|#[^\n]*"),  # spaces and comments
    ("NEWLINE", r"\n"),
    ("NUMBER", r"\d+(?:\.\d+)?(?![\w.])"),
    ("STRING", r'"[^"\n]*"'),
    ("WORD", r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*"),
    ("SYMBOL", r"==|!=|<=|>=|<|>|\(|\)|\[|\]|,"),
]
TOKEN = re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in PATTERNS), re.ASCII)


@dataclass
class Token:
    kind: str    # NUMBER, STRING, WORD, SYMBOL, END, or a keyword such as RULE
    value: object
    line: int
    column: int


def tokenize(text):
    if len(text) > MAX_LENGTH:
        raise RuleError(f"the text is longer than {MAX_LENGTH} characters", 1, 1)

    tokens = []
    line, line_start, position = 1, 0, 0
    while position < len(text):
        column = position - line_start + 1
        match = TOKEN.match(text, position)
        if match is None:
            if text[position] == '"':
                raise RuleError("this text has no closing quote", line, column)
            raise RuleError(f"unexpected character {text[position]!r}", line, column)

        kind, value = match.lastgroup, match.group()
        position = match.end()
        if kind == "NEWLINE":
            line, line_start = line + 1, position
            continue
        if kind == "SPACE":
            continue

        if kind == "NUMBER":
            value = float(value) if "." in value else int(value)
        elif kind == "STRING":
            value = value[1:-1]
        elif kind == "WORD" and value in KEYWORDS:
            kind = value
        tokens.append(Token(kind, value, line, column))

    tokens.append(Token("END", "", line, len(text) - line_start + 1))
    return tokens
