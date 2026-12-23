# Recommendations: a mix of two scores.
# - ratings: stories that the same readers liked together (item-based collaborative filtering)
# - text: stories with words and genres like the ones you liked (see textsim.py)
# A story with few ratings is judged mostly by its text, so new stories can be recommended too.
import html
import re
import numpy as np
import pandas as pd
from django.core.cache import cache
from django.db.models import Avg, Count
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from . import config, textsim
from .models import Rating, Story

CACHE_KEY = "similarity_matrix"
TEXT_KEY = "text_vectors"
CACHE_SECONDS = 3600


def similarity_from_ratings(ratings, min_shared=2):
    """ratings: DataFrame with columns user_id, story_id, value.
    Returns a story x story DataFrame of similarities between -1 and 1."""
    if ratings.empty:
        return pd.DataFrame()
    ratings = ratings.astype({"value": float})

    table = ratings.pivot_table(index="user_id", columns="story_id", values="value")   # NaN = not rated
    mask = table.notna().astype(float)                                # 1 where the reader rated the story
    centred = table.sub(table.mean(axis=1), axis=0).fillna(0.0)       # rating minus the reader's own average

    numerator = centred.T @ centred          # sum over readers of (a * b); zero unless the reader rated both
    squares = (centred ** 2).T @ mask        # [i, j] = squared centred ratings of i, over readers who rated j
    shared = mask.T @ mask                   # [i, j] = number of readers who rated both i and j
    denominator = np.sqrt(squares) * np.sqrt(squares.T)

    sim = numerator / denominator.where(denominator > 0)     # divide only where the denominator is not 0
    sim = sim.where(shared >= min_shared, 0.0).fillna(0.0)   # too few shared raters: similarity 0

    values = sim.to_numpy(copy=True)
    np.fill_diagonal(values, 0.0)                            # a story is not "similar" to itself
    return pd.DataFrame(values, index=sim.index, columns=sim.columns)


def get_similarity():
    """The similarity matrix, from the cache when possible."""
    sim = cache.get(CACHE_KEY)
    if sim is None:
        rows = Rating.objects.values("user_id", "story_id", "value")
        ratings = pd.DataFrame(list(rows), columns=["user_id", "story_id", "value"])
        sim = similarity_from_ratings(ratings, config.get("recommend.min_shared_raters"))
        cache.set(CACHE_KEY, sim, CACHE_SECONDS)
    return sim


def clear_cache():
    cache.delete_many([CACHE_KEY, TEXT_KEY])


def get_vectors():
    """The word vectors of all public stories, from the cache when possible."""
    found = cache.get(TEXT_KEY)
    if found is None:
        documents = {}
        for story in Story.objects.public().prefetch_related("genres"):
            text = html.unescape(re.sub(r"<[^>]*>", " ", story.content))
            documents[story.pk] = textsim.words_of(f"{story.title} {text}", [g.name for g in story.genres.all()])
        found = textsim.vectors(documents)
        cache.set(TEXT_KEY, found, CACHE_SECONDS)
    return found


def score_candidates(sim, my_ratings):
    """my_ratings: {story_id: value} of one reader. Returns a Series story_id -> score."""
    mean = sum(my_ratings.values()) / len(my_ratings)
    scores = pd.Series(0.0, index=sim.columns)
    for story_id, value in my_ratings.items():
        if story_id in sim.index:
            scores += sim.loc[story_id] * (value - mean)     # similarity x (rating - average)
    return scores


def text_scores(vectors, my_ratings, candidates):
    """Like score_candidates, but the similarity comes from the words of the stories."""
    mean = sum(my_ratings.values()) / len(my_ratings)
    return pd.Series({
        candidate: sum(textsim.similarity(vectors.get(candidate, {}), vectors.get(rated, {})) * (value - mean)
                       for rated, value in my_ratings.items())
        for candidate in candidates
    }, dtype=float)


def blend(ratings_score, text_score, rating_counts, half):
    """Mix the two scores. The more ratings a story has, the more the ratings score counts:
    none at 0 ratings, half at `half` ratings. Both are first put on the same scale (-1 to 1)."""
    def scaled(scores):
        largest = scores.abs().max()
        return scores / largest if largest > 0 else scores * 0.0

    counts = pd.Series([rating_counts.get(i, 0) for i in text_score.index], index=text_score.index, dtype=float)
    weight = counts / (counts + half)
    by_ratings = scaled(ratings_score.reindex(text_score.index).fillna(0.0))
    return weight * by_ratings + (1 - weight) * scaled(text_score)


def top_rated_ids(user, my_ratings, limits):
    """Fallback: best-rated public stories with enough ratings (not the reader's own, not already rated)."""
    stories = (
        Story.objects.public()
        .exclude(author=user)
        .exclude(id__in=list(my_ratings))
        .annotate(num=Count("ratings"), avg=Avg("ratings__value"))
        .filter(num__gte=limits["recommend.top_min_ratings"])
        .order_by("-avg", "-num", "-created_at")
    )
    return list(stories.values_list("id", flat=True)[:limits["recommend.count"]])


def recommend_for(user):
    """Returns (mode, story ids in order, number of ratings the reader has given)."""
    my_ratings = dict(Rating.objects.filter(user=user).values_list("story_id", "value"))

    limits = config.values()

    if len(my_ratings) >= limits["recommend.min_ratings"]:
        candidates = (Story.objects.public().exclude(author=user).exclude(id__in=list(my_ratings))
                      .annotate(num=Count("ratings")).order_by("-created_at").values_list("id", "num"))
        rating_counts = dict(candidates)
        scores = blend(score_candidates(get_similarity(), my_ratings),
                       text_scores(get_vectors(), my_ratings, list(rating_counts)),
                       rating_counts, limits["recommend.text_weight_ratings"])
        scores = scores[scores > 0].sort_values(ascending=False, kind="stable")
        if len(scores) > 0:
            return "personalised", [int(i) for i in scores.index[:limits["recommend.count"]]], len(my_ratings)

    return "top_rated", top_rated_ids(user, my_ratings, limits), len(my_ratings)


@receiver([post_save, post_delete], sender=Rating)
def clear_cache_when_ratings_change(sender, **kwargs):
    """Any rating saved or deleted (also by deleting a story or a user) makes the matrix out of date."""
    clear_cache()


@receiver([post_save, post_delete], sender=Story)
def clear_text_cache_when_stories_change(sender, **kwargs):
    cache.delete(TEXT_KEY)
