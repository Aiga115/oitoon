"""Who is told what. Every notification is made here."""
from .models import Comment, Follow, Notification, Story

# What the writer reads after a change of state. Other changes are their own, so no message.
MESSAGES = {
    "hold": "is waiting for review",
    "hide": "was hidden",
    "approve": "was approved",
    "reject": "was rejected",
}


def followers_of_new_story(story):
    """Tell the followers, the first time the story is public, however it got there."""
    if not Story.objects.public().filter(pk=story.pk).exists():  # also while it is being checked
        return
    # Only one request can flip the flag, so nobody is told twice.
    if not Story.objects.filter(pk=story.pk, announced=False).update(announced=True):
        return
    story.announced = True
    text = f'{story.author.username} published "{story.title}"'
    Notification.objects.bulk_create(
        Notification(user_id=follow.follower_id, story=story, text=text)
        for follow in Follow.objects.filter(author_id=story.author_id))


def reply(comment):
    """Tell the person who was answered, the first time the reply is public."""
    answered = comment.answered
    if not answered or comment.state != "public" or answered.author_id == comment.author_id:
        return
    # Only one request can flip the flag, so nobody is told twice.
    if not Comment.objects.filter(pk=comment.pk, announced=False).update(announced=True):
        return
    comment.announced = True
    text = f'{comment.author.username} replied to your comment on "{comment.story.title}"'
    Notification.objects.create(user=answered.author, story=comment.story, text=text[:700])


def moderation(user, story, thing, action, actor, note=""):
    """Tell the writer of a story or a comment what happened to it."""
    if action not in MESSAGES or actor == user:
        return
    reason = f": {note.strip()}" if action == "reject" and note.strip() else ""
    Notification.objects.create(user=user, story=story, text=f"{thing} {MESSAGES[action]}{reason}"[:700])
