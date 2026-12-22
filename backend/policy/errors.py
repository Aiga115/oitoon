class RuleError(Exception):
    """A mistake in a rule, with the place where it is."""

    def __init__(self, message, line, column):
        super().__init__(f"line {line}, column {column}: {message}")
        self.message = message
        self.line = line
        self.column = column
