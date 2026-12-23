"""AI checks that run in the background, so that publishing does not wait for the AI.

The jobs are rows in the database (AiJob), and one thread of the web server works through them.
No other program is needed. A job left over after a restart is picked up the next time the
thread is started.
"""
import html
import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections, transaction
from django.db.models import F
from django.utils import timezone

from policy import workflow

from . import config, moderation, notify
from .models import AiJob, Comment, Genre, Story

logger = logging.getLogger(__name__)

TRIES = 3
BUDGET = 60                        # seconds the AI may take for one text; nobody is waiting
STUCK_AFTER = timedelta(minutes=3)  # a job "running" this long was cut off, for example by a restart
SUGGESTIONS = 3                    # at most this many genres

wake = threading.Event()
lock = threading.Lock()
working = False


# ---------- asking for a check

def submit(story=None, comment=None):
    """Put a check in the queue, unless one is already waiting for the same text."""
    AiJob.objects.get_or_create(story=story, comment=comment, status="pending")


def check_story(story):
    """A story was published or changed: run the rules now, or after the AI has read it."""
    if story.status == Story.DRAFT:  # drafts are never sent
        return
    provider = moderation.ai_provider()
    needs_ai = bool(provider) and moderation.rules_need_ai(["story.publish"])
    story.checking = needs_ai
    story.save(update_fields=["checking"])
    if not needs_ai:
        moderation.check_publication(story)
        notify.followers_of_new_story(story)
    if needs_ai or (provider and config.get("ai.suggest_genres")):
        submit(story=story)


def check_comment(comment):
    """A comment was written or changed."""
    if not (moderation.ai_provider() and moderation.rules_need_ai(["comment.create"])):
        moderation.check_comment(comment, "comment.create")
        notify.reply(comment)
        return
    if comment.state == workflow.PUBLIC:  # nobody else sees it until it is checked
        comment.state = "checking"
        comment.save(update_fields=["state"])
    submit(comment=comment)


# ---------- doing the checks

def start():
    """Call after the job is saved (outside any transaction)."""
    global working
    if settings.AI_JOBS == "inline":  # tests: do it at once, in the same thread
        run_pending()
        return
    with lock:
        wake.set()
        if not working:
            working = True
            threading.Thread(target=work, daemon=True).start()


def work():
    global working
    try:
        while True:
            wake.clear()
            run_pending()
            with lock:
                if not wake.is_set():  # nothing new arrived while we were busy
                    return
    finally:
        with lock:
            working = False
        close_old_connections()


def run_pending():
    AiJob.objects.filter(status="running", updated_at__lt=timezone.now() - STUCK_AFTER).update(status="pending")
    while job := claim():
        run(job)


def claim():
    """Take the oldest waiting job. The update succeeds for one worker only."""
    for job in AiJob.objects.filter(status="pending").order_by("id")[:20]:
        if AiJob.objects.filter(pk=job.pk, status="pending").update(
                status="running", tries=F("tries") + 1, updated_at=timezone.now()):
            job.refresh_from_db()
            return job
    return None


def run(job):
    try:
        finish_story(job.story_id) if job.story_id else finish_comment(job.comment_id)
        job.status = "done"
    except Exception:
        logger.exception("AI job %s failed (try %s)", job.pk, job.tries)
        job.status = "pending" if job.tries < TRIES else "failed"
        if job.status == "failed":
            give_up(job)
    AiJob.objects.filter(pk=job.pk).update(status=job.status, updated_at=timezone.now())


def text_of(story):
    return story.title, story.content


def finish_story(pk):
    story = Story.objects.get(pk=pk)
    provider = moderation.ai_provider()
    facts, genre_scores = {}, {}
    if provider and story.status != Story.DRAFT:
        genres = list(Genre.objects.values_list("name", flat=True)) if config.get("ai.suggest_genres") else []
        facts, genre_scores = moderation.analyse(story.title, story.content, provider, genres, BUDGET)
    settle_story(pk, text_of(story), facts, genre_scores)


@transaction.atomic
def settle_story(pk, checked_text, facts, genre_scores):
    story = Story.objects.select_for_update().get(pk=pk)
    if facts and text_of(story) != checked_text:  # changed while the AI was reading: check again
        submit(story=story)
        return
    needed = config.get("ai.genre_min_percent") / 100
    chosen = set(story.genres.values_list("name", flat=True))
    best = sorted(genre_scores.items(), key=lambda item: -item[1])
    story.suggested_genres = [name for name, value in best if value >= needed and name not in chosen][:SUGGESTIONS]
    waiting, story.checking = story.checking, False
    story.save(update_fields=["checking", "suggested_genres"])
    if waiting and story.status != Story.DRAFT:
        moderation.check_publication(story, facts)
        notify.followers_of_new_story(story)


def finish_comment(pk):
    comment = Comment.objects.get(pk=pk)
    provider = moderation.ai_provider()
    facts = {}
    if provider:
        facts = moderation.analyse("", as_html(comment.text), provider, budget=BUDGET)[0]
    settle_comment(pk, comment.text, facts)


@transaction.atomic
def settle_comment(pk, checked_text, facts):
    comment = Comment.objects.select_for_update().get(pk=pk)
    if facts and comment.text != checked_text:
        submit(comment=comment)
        return
    if comment.state == "checking":
        comment.state = workflow.PUBLIC
        comment.save(update_fields=["state"])
    moderation.check_comment(comment, "comment.create", facts)
    notify.reply(comment)


def give_up(job):
    """Never leave a text waiting for ever: tell the rules the check could not run."""
    facts = {"ai.toxicity": None, "ai.spam": None, "ai.status": "unavailable"}
    if job.story_id:
        story = Story.objects.get(pk=job.story_id)
        settle_story(story.pk, text_of(story), facts, {})
    else:
        comment = Comment.objects.get(pk=job.comment_id)
        settle_comment(comment.pk, comment.text, facts)


def as_html(text):
    """A comment is plain text. The AI check reads HTML, so each line becomes a paragraph."""
    return "".join(f"<p>{html.escape(line)}</p>" for line in text.splitlines())
