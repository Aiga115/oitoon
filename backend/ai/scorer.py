"""Rate a whole story: use saved scores, retry, stop in time, and join the results."""
import hashlib
import logging
import time

from .providers import ProviderError

logger = logging.getLogger(__name__)

TRIES = 3
CALL_TIMEOUT = 5  # seconds for one request


def score(chunks, provider, cache, budget=10, clock=time.monotonic, sleep=time.sleep):
    """Returns (toxicity, status).

    toxicity is the highest score of any piece, so one bad paragraph cannot hide in a long story.
    status is "ok" (all pieces rated), "partial" (some) or "unavailable" (none, toxicity is None).
    cache is a dict, or anything with get(key) and cache[key] = value.
    """
    deadline = clock() + budget  # the author is waiting, so we never take longer
    scores, broken = [], False
    for chunk in chunks:
        key = hashlib.sha256(f"{provider.name}\n{chunk}".encode()).hexdigest()
        value = cache.get(key)
        if value is None and not broken:
            try:
                value = rate_with_retries(chunk, provider, deadline, clock, sleep)
                cache[key] = value
            except ProviderError as error:
                logger.warning("toxicity check failed: %s", error)
                broken = True  # do not keep asking a service that does not work
        if value is not None:
            scores.append(value)
    if not scores:
        return None, "unavailable"
    return max(scores), "ok" if len(scores) == len(chunks) else "partial"


def rate_with_retries(chunk, provider, deadline, clock, sleep):
    for attempt in range(1, TRIES + 1):
        left = deadline - clock()
        if left <= 0:
            raise ProviderError("no time left")
        try:
            return provider.rate(chunk, timeout=min(CALL_TIMEOUT, left))
        except ProviderError as error:
            pause = max(error.wait, 0.5 * 2 ** (attempt - 1))  # 0.5 s, then 1 s
            if not error.retry or attempt == TRIES or clock() + pause >= deadline:
                raise
            sleep(pause)
