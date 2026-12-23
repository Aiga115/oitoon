import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from .chunks import split_text
from .providers import FakeProvider, GroqProvider, ProviderError, make_provider
from .scorer import score


class Scripted:
    """A service that gives the prepared answers one by one (a number, or an error)."""
    name = "scripted"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = 0

    def rate(self, text, timeout, genres=()):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, dict):
            return answer
        return {"toxicity": answer, "spam": 0.0, "genres": {name: answer for name in genres}}


BUSY = ProviderError("busy", retry=True)


def run(chunks, provider, cache=None, **options):
    """(toxicity, status), which is what most tests look at."""
    scores, status = score(chunks, provider, {} if cache is None else cache, sleep=lambda s: None, **options)
    return scores and scores["toxicity"], status


class ChunkTests(unittest.TestCase):
    def test_html_becomes_plain_paragraphs(self):
        self.assertEqual(split_text("<p>Tom &amp; <b>Ann</b></p><p>Bye</p>"), ["Tom & Ann\nBye"])

    def test_no_piece_is_too_long_and_nothing_is_lost(self):
        content = "<p>" + "word " * 100 + "</p><p>" + "x" * 130 + "</p>"
        chunks = split_text(content, size=50)
        self.assertTrue(all(len(chunk) <= 50 for chunk in chunks))
        self.assertEqual("".join("".join(chunks).split()), "word" * 100 + "x" * 130)


class ScorerTests(unittest.TestCase):
    def test_the_worst_piece_decides(self):
        self.assertEqual(run(["a", "b", "c"], Scripted(0.1, 0.9, 0.2)), (0.9, "ok"))

    def test_saved_scores_are_not_asked_again(self):
        cache, provider = {}, Scripted(0.3)
        run(["a"], provider, cache)
        self.assertEqual(run(["a"], provider, cache), (0.3, "ok"))
        self.assertEqual(provider.calls, 1)

    def test_a_busy_service_is_tried_again(self):
        provider = Scripted(BUSY, BUSY, 0.4)
        self.assertEqual(run(["a"], provider), (0.4, "ok"))
        self.assertEqual(provider.calls, 3)

    def test_a_wrong_key_is_not_tried_again(self):
        provider = Scripted(ProviderError("401"))
        self.assertEqual(run(["a", "b"], provider), (None, "unavailable"))
        self.assertEqual(provider.calls, 1)

    def test_some_pieces_fail(self):
        self.assertEqual(run(["a", "b"], Scripted(0.7, ProviderError("401"))), (0.7, "partial"))

    def test_no_time_left(self):
        provider = Scripted()
        self.assertEqual(run(["a"], provider, budget=0), (None, "unavailable"))
        self.assertEqual(provider.calls, 0)


class AggregationTests(unittest.TestCase):
    def rate(self, toxicity, spam, fantasy):
        return {"toxicity": toxicity, "spam": spam, "genres": {"Fantasy": fantasy}}

    def test_worst_toxicity_and_spam_but_average_genres(self):
        provider = Scripted(self.rate(0.1, 0.9, 1.0), self.rate(0.5, 0.0, 0.0))
        scores, _ = score(["a" * 30, "b" * 10], provider, {}, genres=["Fantasy"])
        self.assertEqual(scores, {"toxicity": 0.5, "spam": 0.9, "genres": {"Fantasy": 0.75}})

    def test_a_saved_score_without_the_genres_is_asked_again(self):
        cache, provider = {}, Scripted(0.3, 0.3)
        score(["a"], provider, cache)
        score(["a"], provider, cache, genres=["Fantasy"])
        score(["a"], provider, cache)
        self.assertEqual(provider.calls, 2)


def groq_reply(content):
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode())


class ProviderTests(unittest.TestCase):
    def test_fake(self):
        self.assertGreater(FakeProvider().rate("You IDIOT!", 1)["toxicity"], 0.9)
        self.assertLess(FakeProvider().rate("A calm day", 1)["toxicity"], 0.1)
        self.assertGreater(FakeProvider().rate("Click for free money", 1)["spam"], 0.9)

    def test_which_provider(self):
        self.assertIsNone(make_provider("", "", "m"))
        self.assertIsNone(make_provider("off", "key", "m"))
        self.assertIsInstance(make_provider("", "key", "m"), GroqProvider)

    def test_groq_reads_the_scores(self):
        answer = '{"toxicity": 0.8, "spam": 0.1, "genres": {"Horror": 0.6, "Made up": 1}}'
        with patch("urllib.request.urlopen", return_value=groq_reply(answer)):
            self.assertEqual(GroqProvider("k", "m").rate("text", 1, ["Horror", "Drama"]),
                             {"toxicity": 0.8, "spam": 0.1, "genres": {"Horror": 0.6, "Drama": 0.0}})

    def test_groq_refuses_a_strange_answer(self):
        for content in ("no idea", '{"toxicity": 7, "spam": 0}', '{"toxicity": "high", "spam": 0}',
                        '{"toxicity": 0.5}', "[1]"):
            with patch("urllib.request.urlopen", return_value=groq_reply(content)):
                with self.assertRaises(ProviderError):
                    GroqProvider("k", "m").rate("text", 1)

    def test_groq_errors(self):
        for code, retry in ((401, False), (429, True), (503, True)):
            error = urllib.error.HTTPError("url", code, "x", {}, None)
            with patch("urllib.request.urlopen", side_effect=error):
                with self.assertRaises(ProviderError) as caught:
                    GroqProvider("k", "m").rate("text", 1)
            self.assertEqual(caught.exception.retry, retry)
