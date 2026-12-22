"""Connects the rule language (backend/policy/) to the stories in the database."""
import html
import logging
import re

import nh3
from django.conf import settings
from django.db.models import Avg
from django.utils import timezone

import ai
from policy import RuleError, evaluate, load, uses, workflow

from .models import AiScore, ModerationEvent, PolicyDecision, PolicyRule, Rating, Story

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


class SavedScores:
    """The cache of the AI check, kept in the database."""

    def get(self, key):
        return AiScore.objects.filter(key=key).values_list("score", flat=True).first()

    def __setitem__(self, key, score):
        AiScore.objects.get_or_create(key=key, defaults={"score": score})


def ai_facts(title, content):
    """Ask the AI about a text. Call it outside a transaction, because it can take seconds.

    Returns {} when the check is off or no active rule needs it, so nothing is sent.
    """
    provider = ai.make_provider(settings.AI_PROVIDER, settings.GROQ_API_KEY, settings.AI_MODEL)
    if provider is None or not uses(active_rules(), "ai."):
        return {}
    chunks = ai.split_text(f"<p>{html.escape(title)}</p>{content}")
    toxicity, status = ai.score(chunks, provider, SavedScores())
    return {"ai.toxicity": toxicity, "ai.status": status}


def rule_uses_ai(name):
    """Does the rule with this name read an AI fact? Used to explain a decision."""
    row = PolicyRule.objects.filter(name=name).first()
    try:
        return bool(row) and uses(load(row.text), "ai.")
    except RuleError:
        return False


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


def check_publication(story, extra_facts=None):
    """Run the rules on a story that is being published. A rule can only make it stricter."""
    facts = {**facts_for(story), **(extra_facts or {})}
    decision = evaluate(active_rules(), "story.publish", facts)
    if not decision.winner:
        return
    action = "hide" if "HIDE" in decision.actions else "hold"
    if workflow.can(story.state, action, workflow.RULES):
        move(story, action, workflow.RULES)
    PolicyDecision.objects.create(story=story, actions=decision.actions, winner=decision.winner,
                                  matched=decision.matched, facts=facts)
