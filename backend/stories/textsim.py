"""How alike two stories are, judged by their words. Our own TF-IDF, in plain Python.

A word counts more when a story uses it often, and less when many stories use it.
"""
import math
import re
from collections import Counter

MAX_WORDS = 3000   # of one story
GENRE_WEIGHT = 3   # a shared genre counts like a word used this many times
MANY_STORIES = 20  # from here on, a word in half of all stories is ignored


def words_of(text, genres=()):
    """The words of a story. Genres are added as words of their own."""
    words = re.findall(r"[^\W\d_]{3,}", text.lower())[:MAX_WORDS]
    return words + [f"genre:{name}" for name in genres] * GENRE_WEIGHT


def vectors(documents):
    """documents: {id: list of words}. Returns {id: {word: weight}}, each vector of length 1."""
    total = len(documents)
    used_in = Counter(word for words in documents.values() for word in set(words))
    result = {}
    for key, words in documents.items():
        weights = {}
        for word, count in Counter(words).items():
            # A word in half of many stories ("the", "and") says nothing. No word list is needed.
            if total >= MANY_STORIES and used_in[word] > total / 2 and not word.startswith("genre:"):
                continue
            weight = (1 + math.log(count)) * math.log(total / used_in[word])  # 0 when every story has it
            if weight > 0:
                weights[word] = weight
        length = math.sqrt(sum(w * w for w in weights.values()))
        result[key] = {word: w / length for word, w in weights.items()} if length else {}
    return result


def similarity(a, b):
    """The cosine of two vectors: 0 (no word in common) to 1 (the same words)."""
    if len(b) < len(a):
        a, b = b, a
    return sum(weight * b.get(word, 0.0) for word, weight in a.items())
