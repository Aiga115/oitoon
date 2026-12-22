"""Connects the rule language (backend/policy/) to the stories in the database."""
import html
import logging
import re

import nh3
from django.db.models import Avg
from django.utils import timezone

from policy import RuleError, evaluate, load, workflow

from .models import ModerationEvent, PolicyDecision, PolicyRule, Rating, Story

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


def move(story, action, role, actor=None, note=""):
    """Change the state of a story and write it in its history."""
    before = story.state
    story.state = workflow.apply(before, action, role, note)
    story.save(update_fields=["is_published", "in_review", "rejected"])
    ModerationEvent.objects.create(story=story, action=action, from_state=before,
                                   to_state=story.state, actor=actor, note=note.strip()[:500])
    if action in ("approve", "reject"):
        story.decisions.filter(outcome="").update(
            outcome="approved" if action == "approve" else "rejected",
            reviewed_by=actor, reviewed_at=timezone.now())


def check_publication(story):
    """Run the rules on a story that is being published. A rule can only make it stricter."""
    facts = facts_for(story)
    decision = evaluate(active_rules(), "story.publish", facts)
    if not decision.winner:
        return
    action = "hide" if "HIDE" in decision.actions else "hold"
    if workflow.can(story.state, action, workflow.RULES):
        move(story, action, workflow.RULES)
    PolicyDecision.objects.create(story=story, actions=decision.actions, winner=decision.winner,
                                  matched=decision.matched, facts=facts)
