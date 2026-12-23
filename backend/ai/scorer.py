"""Rate a whole story: use saved scores, retry, stop in time, and join the results."""
import hashlib
import logging
import time

from .providers import ProviderError

logger = logging.getLogger(__name__)

TRIES = 3
CALL_TIMEOUT = 5  # seconds for one request


def score(chunks, provider, cache, genres=(), budget=10, clock=time.monotonic, sleep=time.sleep):
    """Returns (scores, status).

    scores is {"toxicity": n, "spam": n, "genres": {name: n}}, or None when no piece was rated.
    toxicity and spam are the highest of any piece, so one bad paragraph cannot hide in a long story.
    A genre is the average over the pieces, where a longer piece counts for more.
    status is "ok" (all pieces rated), "partial" (some) or "unavailable" (none).
    cache is a dict, or anything with get(key) and cache[key] = value.
    """
    deadline = clock() + budget  # we never take longer than this
    rated, broken = [], False    # rated: (length of the piece, its scores)
    for chunk in chunks:
        key = hashlib.sha256(f"{provider.name}\n{chunk}".encode()).hexdigest()
        value = cache.get(key)
        if value is not None and not set(genres) <= set(value["genres"]):
            value = None  # saved before these genres were asked about
        if value is None and not broken:
            try:
                value = rate_with_retries(chunk, provider, genres, deadline, clock, sleep)
                cache[key] = value
            except ProviderError as error:
                logger.warning("AI check failed: %s", error)
                broken = True  # do not keep asking a service that does not work
        if value is not None:
            rated.append((len(chunk), value))
    if not rated:
        return None, "unavailable"
    total = sum(length for length, _ in rated)
    scores = {
        "toxicity": max(value["toxicity"] for _, value in rated),
        "spam": max(value["spam"] for _, value in rated),
        "genres": {name: round(sum(length * value["genres"][name] for length, value in rated) / total, 2)
                   for name in genres},
    }
    return scores, "ok" if len(rated) == len(chunks) else "partial"


def rate_with_retries(chunk, provider, genres, deadline, clock, sleep):
    for attempt in range(1, TRIES + 1):
        left = deadline - clock()
        if left <= 0:
            raise ProviderError("no time left")
        try:
            return provider.rate(chunk, timeout=min(CALL_TIMEOUT, left), genres=genres)
        except ProviderError as error:
            pause = max(error.wait, 0.5 * 2 ** (attempt - 1))  # 0.5 s, then 1 s
            if not error.retry or attempt == TRIES or clock() + pause >= deadline:
                raise
            sleep(pause)
