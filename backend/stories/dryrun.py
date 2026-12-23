"""Try a rule on what is already published, without changing anything.

Facts are worked out as they were when the text was written, as far as the database knows.
Nothing is sent to the AI service: only scores it has already given are used.
"""
import html

from django.conf import settings

import ai
from policy import evaluate, uses

from .models import Comment, Story
from .moderation import SavedScores, active_rules, comment_facts, facts_for

NEWEST = 500  # how many are tried
SHOWN = 20    # how many matches are listed


class NoCalls:
    """Stands in for the AI service. It has the same name, so the saved scores are found."""

    def __init__(self, name):
        self.name = name

    def rate(self, text, timeout):
        raise ai.ProviderError("a test run does not call the service")


def saved_ai_facts(title, content):
    provider = ai.make_provider(settings.AI_PROVIDER, settings.GROQ_API_KEY, settings.AI_MODEL)
    if provider is None:
        return {}
    chunks = ai.split_text(f"<p>{html.escape(title)}</p>{content}")
    toxicity, status = ai.score(chunks, NoCalls(provider.name), SavedScores())
    return {"ai.toxicity": toxicity, "ai.status": status}


def items(event):
    """(facts, title and content for the AI, what to show) for each story or comment."""
    if event == "story.publish":
        stories = Story.objects.public().select_related("author").prefetch_related("genres")
        for story in stories.order_by("-created_at")[:NEWEST]:
            yield (facts_for(story, at=story.created_at), (story.title, story.content),
                   {"story": story.pk, "title": story.title, "author": story.author.username})
        return
    comments = Comment.objects.filter(state="public").select_related("author", "story")
    for comment in comments.order_by("-created_at")[:NEWEST]:
        facts = comment_facts(comment, at=comment.created_at)
        if event != "report.create":
            del facts["reports.count"]
        elif not facts["reports.count"]:
            continue  # this event only happens to reported comments
        yield (facts, ("", f"<p>{html.escape(comment.text)}</p>"),
               {"story": comment.story_id, "title": comment.text[:80], "author": comment.author.username})


def dry_run(rule, replaces=None):
    """rule is a checked rule. replaces is the name of the saved rule being edited."""
    others = [r for r in active_rules() if r.name not in (rule.name, replaces)]
    needs_ai = uses([rule], "ai.")
    checked = found = overruled = not_rated = 0
    matches = []
    for facts, text, shown in items(rule.event):
        checked += 1
        if needs_ai:
            facts.update(saved_ai_facts(*text))
            not_rated += facts.get("ai.status") != "ok"
        if not evaluate([rule], rule.event, facts).winner:
            continue
        found += 1
        winner = evaluate([rule, *others], rule.event, facts).winner
        overruled += winner != rule.name
        if len(matches) < SHOWN:
            matches.append({**shown, "decided_by": winner})
    return {"name": rule.name, "event": rule.event, "actions": [a.name for a in rule.actions],
            "checked": checked, "matched": found, "overruled": overruled,
            "not_rated": not_rated, "matches": matches}
