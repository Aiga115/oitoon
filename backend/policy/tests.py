import unittest
from pathlib import Path
from unittest import TestCase

from . import RuleError, evaluate, load, parse
from .tokenizer import tokenize

EXAMPLES = (Path(__file__).parent / "examples.rules").read_text()


def rule(condition, name="r", priority=1, action="HIDE"):
    return f"RULE {name} PRIORITY {priority} ON story.publish WHEN {condition} THEN {action}"


def facts(**changes):
    values = {
        "story.words": 800,
        "story.genres": ["Fantasy"],
        "author.story_count": 4,
        "author.account_age_days": 100,
        "author.average_rating": 4.0,
    }
    values.update({name.replace("__", "."): value for name, value in changes.items()})
    return values


class TokenizerTests(TestCase):
    def test_splits_text_and_remembers_the_place(self):
        tokens = tokenize("story.words > 5000\nAND")
        self.assertEqual([t.value for t in tokens], ["story.words", ">", 5000, "AND", ""])
        self.assertEqual((tokens[3].line, tokens[3].column), (2, 1))

    def test_bad_character(self):
        with self.assertRaisesRegex(RuleError, "line 1, column 3"):
            tokenize("a $")

    def test_unclosed_text(self):
        with self.assertRaisesRegex(RuleError, "closing quote"):
            tokenize('"Horror')


class ErrorTests(TestCase):
    def assert_refused(self, text, message):
        with self.assertRaisesRegex(RuleError, message):
            load(text)

    def test_mistakes_in_the_structure(self):
        self.assert_refused("", "expected 'RULE'")
        self.assert_refused("RULE a ON story.publish", "expected 'PRIORITY'")
        self.assert_refused(rule("story.words >"), "expected a fact")
        self.assert_refused(rule("(story.words > 1"), "expected '\\)'")
        self.assert_refused(rule("story.words > 1 > 0"), "expected 'THEN'")

    def test_mistakes_in_the_meaning(self):
        self.assert_refused(rule("story.wrods > 1"), "unknown fact story.wrods")
        self.assert_refused(rule("story.genres > 1"), "cannot compare")
        self.assert_refused(rule('story.words == "long"'), "cannot compare")
        self.assert_refused(rule("story.words"), "expected a yes/no")
        self.assert_refused(rule('story.words IN [1, "a"]'), "cannot mix")
        self.assert_refused(rule("story.words > 1", action="DELETE"), "unknown action")
        self.assert_refused(rule("story.words > 1") + "\n" + rule("story.words > 2"), "already a rule")

    def test_error_has_line_and_column(self):
        with self.assertRaises(RuleError) as caught:
            load("RULE a PRIORITY 1 ON story.publish\nWHEN story.wrods > 1\nTHEN HIDE")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 6))

    def test_hostile_text_is_stopped(self):
        self.assert_refused(rule("(" * 1000 + "1 > 0" + ")" * 1000), "inside each other")
        self.assert_refused(rule("NOT " * 1000 + "1 > 0"), "inside each other")
        self.assert_refused("x" * 10_001, "longer than")
        self.assert_refused(rule('__import__("os")'), "expected 'THEN'")

    def test_long_chain_is_allowed(self):
        condition = " OR ".join(["story.words > 1"] * 300)
        self.assertEqual(evaluate(load(rule(condition)), "story.publish", facts()).actions, ["HIDE"])


class EvaluatorTests(TestCase):
    def is_true(self, condition, **changes):
        decision = evaluate(load(rule(condition)), "story.publish", facts(**changes))
        return decision.winner == "r"

    def test_conditions(self):
        self.assertTrue(self.is_true('story.genres CONTAINS "Fantasy"'))
        self.assertTrue(self.is_true("author.story_count IN [3, 4]"))
        self.assertFalse(self.is_true("NOT story.words == 800"))

    def test_and_is_done_before_or(self):
        self.assertTrue(self.is_true("story.words > 1 OR story.words > 1 AND story.words < 1"))
        self.assertFalse(self.is_true("(story.words > 1 OR story.words > 1) AND story.words < 1"))

    def test_missing_fact_is_false(self):
        self.assertFalse(self.is_true("author.average_rating < 2", author__average_rating=None))

    def test_the_example_from_the_plan(self):
        decision = evaluate(load(EXAMPLES), "story.publish",
                            facts(author__story_count=0, story__words=6000))
        self.assertEqual(decision.actions, ["HOLD_FOR_REVIEW"])
        self.assertEqual(decision.winner, "long_first_story")

    def test_ordinary_story_is_published(self):
        self.assertEqual(evaluate(load(EXAMPLES), "story.publish", facts()).actions, [])

    def test_higher_priority_wins(self):
        text = rule("1 > 0", "low", 1, "HIDE") + "\n" + rule("1 > 0", "high", 2, "HOLD_FOR_REVIEW")
        decision = evaluate(load(text), "story.publish", facts())
        self.assertEqual((decision.winner, decision.matched), ("high", ["low", "high"]))

    def test_tie_goes_to_the_stricter_action(self):
        text = rule("1 > 0", "hide", 1, "HIDE") + "\n" + rule("1 > 0", "hold", 1, "HOLD_FOR_REVIEW")
        self.assertEqual(evaluate(load(text), "story.publish", facts()).winner, "hide")

    def test_parse_alone_does_not_check_meaning(self):
        self.assertEqual(len(parse(rule("story.wrods > 1"))), 1)


class EventFactTests(unittest.TestCase):
    def test_a_rule_reads_only_the_facts_of_its_event(self):
        for event, fact in (("comment.create", "story.words"), ("comment.create", "reports.count"),
                            ("story.publish", "comment.words")):
            with self.assertRaisesRegex(RuleError, f"cannot read {fact}"):
                load(f"RULE r PRIORITY 1 ON {event} WHEN {fact} > 1 THEN HIDE")
        load("RULE r PRIORITY 1 ON report.create WHEN reports.count > 1 AND comment.words > 1 THEN HIDE")

