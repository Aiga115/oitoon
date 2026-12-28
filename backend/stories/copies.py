"""Compares a story with the stories of other authors. The method is in backend/similarity/."""
import html
import re

import nh3
from django.db.models import F, Q

import similarity

from .models import Fingerprint, Story


def plain_text(story):
    """The story as text, one line for each paragraph."""
    lines = re.sub(r"</p>|<br\s*/?>", "\n", story.content)
    return html.unescape(nh3.clean(lines, tags=set()))


def save_fingerprint(story):
    signature = similarity.signature(plain_text(story))
    Fingerprint.objects.update_or_create(story=story, defaults={"signature": signature})
    return signature


def closest(story):
    """(percent, story) for the most similar earlier public story of another author.

    Only earlier ones: when somebody copies a story, the original is never the one held.
    """
    mine = similarity.signature(plain_text(story))
    if not mine:
        return 0, None
    others = Story.objects.public().exclude(author=story.author_id).filter(created_at__lt=story.created_at)
    # Signatures are saved, so only new and edited stories have to be read.
    for other in others.filter(Q(fingerprint=None) | Q(fingerprint__made_at__lt=F("updated_at"))):
        save_fingerprint(other)
    saved = Fingerprint.objects.filter(story__in=others).values_list("story_id", "signature")
    best, source = max(((similarity.similarity(mine, theirs), pk) for pk, theirs in saved), default=(0, None))
    if not best:
        return 0, None
    return round(best * 100), Story.objects.get(pk=source)


def compare(story, source):
    """Both stories with the shared passages marked, for the moderator."""
    def side(one, other):
        return {"id": one.pk, "title": one.title, "author": one.author.username,
                "created_at": one.created_at, "paragraphs": similarity.marked(plain_text(one), plain_text(other))}

    now = similarity.similarity(similarity.signature(plain_text(story)), similarity.signature(plain_text(source)))
    return {"percent": round(now * 100), "story": side(story, source), "source": side(source, story)}
