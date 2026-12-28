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
from policy.tree import facts_in

from . import config, copies, notify

from .models import (AiScore, CommentEvent, CommentReport, ModerationEvent, PolicyDecision,
                     PolicyRule, Rating, Story)

logger = logging.getLogger(__name__)


def count_words(content):
    spaced = re.sub(r"</p>|<br\s*/?>", " ", content)  # two paragraphs must not glue together
    return len(html.unescape(nh3.clean(spaced, tags=set())).split())


def author_facts(author, story=None, at=None):
    """Facts about a person. The story being checked is not counted.

    at: look at it as it was then (used by the test run); None means now.
    """
    skip = story.pk if story else None
    earlier = Story.objects.public().filter(author=author).exclude(pk=skip)
    ratings = Rating.objects.filter(story__author=author).exclude(story_id=skip)
    if at:
        earlier = earlier.filter(created_at__lt=at)
    return {
        "author.story_count": earlier.count(),
        "author.account_age_days": ((at or timezone.now()) - author.date_joined).days,
        "author.average_rating": ratings.aggregate(avg=Avg("value"))["avg"],
    }


def facts_for(story, at=None):
    return {
        "story.words": count_words(story.content),
        "story.genres": [genre.name for genre in story.genres.all()],
        **author_facts(story.author, story, at),
    }


def comment_facts(comment, at=None):
    approved = comment.events.filter(action="approve").last()
    reports = CommentReport.objects.filter(comment=comment)
    if approved:  # an admin has seen the older reports
        reports = reports.filter(created_at__gt=approved.created_at)
    return {
        "comment.words": len(comment.text.split()),
        "reports.count": reports.count(),
        **author_facts(comment.author, at=at),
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
        return AiScore.objects.filter(key=key).values_list("result", flat=True).first() or None

    def __setitem__(self, key, result):
        AiScore.objects.update_or_create(key=key, defaults={"result": result})


def ai_provider():
    """The AI service, or None when the check is off."""
    return ai.make_provider(settings.AI_PROVIDER, settings.GROQ_API_KEY, settings.AI_MODEL)


def rules_need_ai(events):
    return uses([rule for rule in active_rules() if rule.event in events], "ai.")


def analyse(title, content, provider, genres=(), budget=10):
    """Ask the AI about a text. Returns (facts for the rules, {genre name: score}).

    Call it outside a transaction, because it can take seconds.
    """
    chunks = ai.split_text(f"<p>{html.escape(title)}</p>{content}")
    scores, status = ai.score(chunks, provider, SavedScores(), genres=genres, budget=budget)
    scores = scores or {"toxicity": None, "spam": None, "genres": {}}
    needed = config.get("ai.genre_min_percent") / 100
    facts = {"ai.toxicity": scores["toxicity"], "ai.spam": scores["spam"], "ai.status": status}
    if genres:
        facts["ai.genres"] = [name for name, value in scores["genres"].items() if value >= needed]
    return facts, scores["genres"]


def ai_facts(title, content, events):
    """The AI facts when the check is on and an active rule needs them, else {} and nothing is sent."""
    provider = ai_provider()
    if provider is None or not rules_need_ai(events):
        return {}
    return analyse(title, content, provider)[0]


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
    notify.moderation(story.author, story, f'Your story "{story.title}"', action, actor, note)
    notify.followers_of_new_story(story)  # an approval can be the first time it is public
    if action in ("approve", "reject"):
        story.decisions.filter(outcome="", comment=None).update(
            outcome="approved" if action == "approve" else "rejected",
            reviewed_by=actor, reviewed_at=timezone.now())


def check_publication(story, extra_facts=None):
    """Run the rules on a story that is being published. A rule can only make it stricter."""
    rules = active_rules()
    facts = {**facts_for(story), **(extra_facts or {})}
    source = None
    if uses([r for r in rules if r.event == "story.publish"], "story.copy"):
        facts["story.copy_percent"], source = copies.closest(story)
    decision = evaluate(rules, "story.publish", facts)
    if not decision.winner:
        return
    action = "hide" if "HIDE" in decision.actions else "hold"
    if workflow.can(story.state, action, workflow.RULES):
        move(story, action, workflow.RULES)
    copied = uses([r for r in rules if r.name in decision.matched], "story.copy")
    PolicyDecision.objects.create(story=story, actions=decision.actions, winner=decision.winner,
                                  matched=decision.matched, facts=facts,
                                  source=source if copied else None)


def move_comment(comment, action, role, actor=None, note=""):
    """The same state machine as for stories, with the comment's own history."""
    before = comment.state
    comment.state = workflow.apply(before, action, role, note)
    comment.save(update_fields=["state"])
    CommentEvent.objects.create(comment=comment, action=action, from_state=before,
                                to_state=comment.state, actor=actor, note=note.strip()[:500])
    notify.moderation(comment.author, comment.story, f'Your comment on "{comment.story.title}"',
                      action, actor, note)
    notify.reply(comment)  # an approval can be the first time it is public
    if action in ("approve", "reject"):
        comment.decisions.filter(outcome="").update(
            outcome="approved" if action == "approve" else "rejected",
            reviewed_by=actor, reviewed_at=timezone.now())


def check_comment(comment, event, extra_facts=None):
    """Run the rules of one event on a comment. A rule can only make it stricter."""
    facts = {**comment_facts(comment), **(extra_facts or {})}
    if event != "report.create":
        del facts["reports.count"]
    decision = evaluate(active_rules(), event, facts)
    if not decision.winner:
        return
    action = "hide" if "HIDE" in decision.actions else "hold"
    if not workflow.can(comment.state, action, workflow.RULES):
        return  # already held or hidden: do not log the same thing again
    move_comment(comment, action, workflow.RULES)
    PolicyDecision.objects.create(story=comment.story, comment=comment, actions=decision.actions,
                                  winner=decision.winner, matched=decision.matched, facts=facts)


FACT_REASONS = [("story.copy_percent", "copy"), ("reports.count", "reported"),
                ("ai.toxicity", "toxic"), ("ai.spam", "spam")]


def reasons(decision):
    """What kinds of problem a decision is about, the deciding rule's first. For the moderator."""
    texts = dict(PolicyRule.objects.filter(name__in=decision.matched).values_list("name", "text"))
    found = []
    for name in sorted(decision.matched, key=lambda n: n != decision.winner):
        try:
            used = {fact.name for rule in load(texts.get(name, "")) for fact in facts_in(rule.condition)}
        except RuleError:
            used = set()
        kinds = [kind for fact, kind in FACT_REASONS if fact in used]
        if "toxic" in kinds and "spam" in kinds:  # one rule for both: name the higher score
            spam = (decision.facts.get("ai.spam") or 0) > (decision.facts.get("ai.toxicity") or 0)
            kinds.remove("toxic" if spam else "spam")
        if any(f.startswith("ai.") for f in used) and decision.facts.get("ai.status") == "unavailable":
            kinds = ["no_ai"]
        found += [kind for kind in kinds or ["rule"] if kind not in found]
    return found
