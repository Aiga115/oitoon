"""Finds copied text, in plain Python (MinHash). No AI service and no Django.

1. The text is cut into "shingles": every run of 4 words, moved on one word at a time.
   A copy with a few changed words still shares most of its shingles with the original.
2. Comparing whole sets of shingles is slow, so each text gets a short "signature": for each
   of 128 different hash functions, the smallest value any of its shingles has.
3. Two texts agree in one place of the signature with the same chance as a shingle is in both
   (their Jaccard similarity). So the share of equal places estimates that similarity.
"""
import hashlib
import random
import re

SHINGLE = 4      # words in one shingle
HASHES = 128     # length of a signature; more is more exact and slower
MIN_WORDS = 30   # shorter texts are not compared: common phrases would look like copies

PRIME = (1 << 61) - 1
_random = random.Random(2026)  # a fixed seed, so saved signatures stay comparable
FUNCTIONS = [(_random.randrange(1, PRIME), _random.randrange(PRIME)) for _ in range(HASHES)]
WORD = re.compile(r"\w+")


def words(text):
    return [word.lower() for word in WORD.findall(text)]


def shingles(word_list):
    """One number for each shingle of the text."""
    runs = (" ".join(word_list[i:i + SHINGLE]) for i in range(len(word_list) - SHINGLE + 1))
    return [int.from_bytes(hashlib.blake2b(run.encode(), digest_size=8).digest(), "big") for run in runs]


def signature(text):
    """The signature of a text, or [] when it is too short to compare."""
    word_list = words(text)
    if len(word_list) < MIN_WORDS:
        return []
    numbers = set(shingles(word_list))
    return [min((a * n + b) % PRIME for n in numbers) for a, b in FUNCTIONS]


def similarity(first, second):
    """0 to 1, estimated from two signatures."""
    if not first or not second:
        return 0.0
    return sum(x == y for x, y in zip(first, second)) / HASHES


def marked(text, other):
    """The text cut into paragraphs of (piece, is it also in the other text) pairs."""
    found = list(WORD.finditer(text))
    numbers = shingles([m.group().lower() for m in found])
    theirs = set(shingles(words(other)))
    shared = [False] * len(found)
    for start, number in enumerate(numbers):
        if number in theirs:
            shared[start:start + SHINGLE] = [True] * SHINGLE

    # pieces: the words, and what stands between them (shared when both neighbours are)
    pieces, end, previous = [], 0, False
    for match, mine in zip(found, shared):
        pieces.append((text[end:match.start()], mine and previous))
        pieces.append((match.group(), mine))
        end, previous = match.end(), mine
    pieces.append((text[end:], False))

    paragraphs = [[]]
    for piece, mine in pieces:
        for i, line in enumerate(piece.split("\n")):
            if i:
                paragraphs.append([])
            if not line:
                continue
            if paragraphs[-1] and paragraphs[-1][-1][1] == mine:
                paragraphs[-1][-1][0] += line
            else:
                paragraphs[-1].append([line, mine])
    return [p for p in paragraphs if p]
