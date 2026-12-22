"""Connects the rule language (backend/policy/) to the stories in the database."""
import html
import logging
import re

import nh3
from django.db.models import Avg
from django.utils import timezone

from policy import RuleError, evaluate, load

from .models import PolicyDecision, PolicyRule, Rating, Story

logger = logging.getLogger(__name__)


def count_words(content):
    spaced = re.sub(r"</p>|<br\s*/?>", " ", content)  # two paragraphs must not glue together
    return len(html.unescape(nh3.clean(spaced, tags=set())).split())


def facts_for(story):
    author = story.author
    earlier = Story.objects.public().filter(author=author).exclude(pk=story.pk)
    ratings = Rating.objects.filter(story__author=author).exclude(story=story)
    return {
        "story.words": count_words(story.content),
        "story.genres": [genre.name for genre in story.genres.all()],
        "author.story_count": earlier.count(),
        "author.account_age_days": (timezone.now() - author.date_joined).days,
        "author.average_rating": ratings.aggregate(avg=Avg("value"))["avg"],
    }


def active_rules():
    rules = []
    for row in PolicyRule.objects.filter(is_active=True):
        try:
            rules += load(row.text)
        except RuleError as error:  # a broken rule must not stop people from publishing
            logger.error("rule %s is skipped: %s", row.name, error)
    return rules


def check_publication(story):
    """Run the rules on a story that is being published. A rule can only make it stricter."""
    facts = facts_for(story)
    decision = evaluate(active_rules(), "story.publish", facts)
    if not decision.winner:
        return
    if "HIDE" in decision.actions:
        story.is_published = False
    if "HOLD_FOR_REVIEW" in decision.actions:
        story.in_review = True
    story.save(update_fields=["is_published", "in_review"])
    PolicyDecision.objects.create(story=story, actions=decision.actions, winner=decision.winner,
                                  matched=decision.matched, facts=facts)


def review(story, admin, approve):
    """An admin ends the review: approve shows the story, reject hides it."""
    story.in_review = False
    story.is_published = approve
    story.save(update_fields=["is_published", "in_review"])
    story.decisions.filter(outcome="").update(
        outcome="approved" if approve else "rejected", reviewed_by=admin, reviewed_at=timezone.now())
