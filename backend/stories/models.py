from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
import os
import uuid

from policy import workflow

from django.db.models.signals import post_delete
from django.dispatch import receiver


def cover_path(instance, filename):
    """Random file name: uploads never collide and the original name is never trusted."""
    ext = os.path.splitext(filename)[1].lower()
    return f"covers/{uuid.uuid4().hex}{ext}"

class Genre(models.Model):
    name = models.CharField(max_length=30, unique=True)
    slug = models.SlugField(max_length=30, unique=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


class Language(models.Model):
    """A language a story can be written in. Administrators edit the list on the Settings page."""
    name = models.CharField(max_length=30, unique=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


class StoryQuerySet(models.QuerySet):
    def public(self):
        """Stories every reader may see: not hidden, not waiting for review and not a draft."""
        return self.filter(is_published=True, in_review=False, checking=False).exclude(status="draft")

class Story(models.Model):
    DRAFT, COMING_OUT, DONE = "draft", "coming_out", "done"
    STATUS_CHOICES = [(DRAFT, "Draft"), (COMING_OUT, "Coming out"), (DONE, "Done")]

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="stories")
    title = models.CharField(max_length=200)
    content = models.TextField()
    cover = models.ImageField(upload_to=cover_path, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=DONE)
    genres = models.ManyToManyField(Genre, related_name="stories", blank=True)
    languages = models.ManyToManyField(Language, related_name="stories", blank=True)
    next_chapter_date = models.DateField(null=True, blank=True)  # when the author plans to add one
    is_published = models.BooleanField(default=True)
    in_review = models.BooleanField(default=False)  # held by a rule until an admin decides
    rejected = models.BooleanField(default=False)  # the author may fix it and send it back
    announced = models.BooleanField(default=False)  # followers are told about a story only once
    checking = models.BooleanField(default=False)  # hidden from readers until the AI check is done
    suggested_genres = models.JSONField(default=list, blank=True)  # names the author has not answered
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = StoryQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    @property
    def state(self):
        """Where the story is in the review process (see policy/workflow.py)."""
        if self.rejected:
            return workflow.REJECTED
        if not self.is_published:
            return workflow.HIDDEN
        return workflow.IN_REVIEW if self.in_review else workflow.PUBLIC

    @state.setter
    def state(self, value):
        self.rejected = value == workflow.REJECTED
        self.in_review = value == workflow.IN_REVIEW
        self.is_published = value in (workflow.PUBLIC, workflow.IN_REVIEW)


class Chapter(models.Model):
    """One part of a story. Story.content always holds all chapters joined, so that the rules,
    the AI check and the recommender read the whole story. A story without rows has one chapter."""
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="chapters")
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=100, blank=True)
    content = models.TextField()

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["story", "number"], name="one_chapter_per_number")]


class Fingerprint(models.Model):
    """A story's MinHash signature, saved so that it is worked out once (see stories/copies.py)."""
    story = models.OneToOneField(Story, on_delete=models.CASCADE, related_name="fingerprint")
    signature = models.JSONField()
    made_at = models.DateTimeField(auto_now=True)


class Rating(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings")
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="ratings")
    value = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "story"], name="one_rating_per_user_story")
        ]

class PolicyRule(models.Model):
    """One rule written by an admin, kept as text (see docs/rule-language.md)."""
    name = models.CharField(max_length=60, unique=True)
    text = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


class RuleVersion(models.Model):
    """What a rule said before and after each change."""
    rule = models.ForeignKey(PolicyRule, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    text = models.TextField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["rule", "number"], name="one_number_per_rule")]


class PolicyDecision(models.Model):
    """The log: why a story was held or hidden, and what an admin decided later."""
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="decisions")
    # Set when the decision is about a comment on that story.
    comment = models.ForeignKey("Comment", null=True, blank=True, on_delete=models.CASCADE,
                                related_name="decisions")
    actions = models.JSONField()
    winner = models.CharField(max_length=60)
    matched = models.JSONField()
    facts = models.JSONField()
    # The story this one looks copied from, when a rule about copies was true.
    source = models.ForeignKey(Story, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    outcome = models.CharField(max_length=10, blank=True)  # "approved" or "rejected"
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class Comment(models.Model):
    """A reader's comment. Its state is moved by policy.workflow, like a story's."""
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comments")
    text = models.TextField(max_length=2000)
    state = models.CharField(max_length=10, default="public")  # public, in_review, rejected, hidden
    # Replies are one level deep: parent is the comment they are shown under,
    # answered is the one actually replied to (the parent, or another reply under it).
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies")
    answered = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    announced = models.BooleanField(default=False)  # the answered person has been told
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]


class CommentEvent(models.Model):
    """The history of a comment: who changed its state, when and why. No actor means the rules."""
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="events")
    action = models.CharField(max_length=10)
    from_state = models.CharField(max_length=10)
    to_state = models.CharField(max_length=10)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                              on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class CommentVote(models.Model):
    """A thumbs up (1) or thumbs down (-1). Each reader has at most one on a comment."""
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="votes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    value = models.SmallIntegerField(choices=[(1, "up"), (-1, "down")])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["comment", "user"], name="one_vote_each")]


class CommentReport(models.Model):
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="reports")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["comment", "user"], name="one_report_each")]


def avatar_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f"avatars/{uuid.uuid4().hex}{ext}"


class Profile(models.Model):
    """What a person tells about themselves. All of it is optional."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    nickname = models.CharField(max_length=30, blank=True)
    bio = models.CharField(max_length=300, blank=True)
    avatar = models.ImageField(upload_to=avatar_path, blank=True)


@receiver(post_delete, sender=Profile)
def delete_avatar_file(sender, instance, **kwargs):
    instance.avatar.delete(save=False)


class Follow(models.Model):
    follower = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="following")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="followers")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["follower", "author"], name="follow_once")]


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="+")  # where a click goes
    text = models.CharField(max_length=700)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class Role(models.Model):
    """A named set of permissions. See stories/rbac.py."""
    name = models.CharField(max_length=30, unique=True)
    staff = models.BooleanField(default=False)  # for staff accounts (the admin login)
    permissions = models.JSONField(default=list)
    builtin = models.BooleanField(default=False)  # cannot be renamed or deleted

    class Meta:
        ordering = ["staff", "id"]


class UserRole(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="user_role")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assigned")


class AiJob(models.Model):
    """An AI check waiting to be done, or done. See stories/jobs.py."""
    story = models.ForeignKey("Story", null=True, blank=True, on_delete=models.CASCADE, related_name="jobs")
    comment = models.ForeignKey("Comment", null=True, blank=True, on_delete=models.CASCADE, related_name="jobs")
    status = models.CharField(max_length=8, default="pending")  # pending, running, done, failed
    tries = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class Setting(models.Model):
    """A value an administrator changed. See stories/config.py."""
    key = models.CharField(max_length=40, unique=True)
    value = models.IntegerField()


class SettingChange(models.Model):
    """The audit log of settings and genres: who changed what, from what, to what."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    what = models.CharField(max_length=100)
    old = models.CharField(max_length=40, blank=True)
    new = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class AiScore(models.Model):
    """A saved answer of the AI check, so the same text is never sent twice."""
    key = models.CharField(max_length=64, unique=True)  # fingerprint of model + text
    result = models.JSONField(default=dict)  # {"toxicity": n, "spam": n, "genres": {name: n}}
    created_at = models.DateTimeField(auto_now_add=True)


class ModerationEvent(models.Model):
    """One change of state: who did it, when and why. An empty actor means the rules."""
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="events")
    action = models.CharField(max_length=10)
    from_state = models.CharField(max_length=10)
    to_state = models.CharField(max_length=10)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                              on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


@receiver(post_delete, sender=Story)
def delete_cover_file(sender, instance, **kwargs):
    """When a story is deleted (also by cascade from a user), remove its image file too."""
    if instance.cover:
        instance.cover.delete(save=False)