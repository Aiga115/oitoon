import re
import html
import nh3
from django.contrib.auth.models import User
from django.utils import timezone
from django.db import transaction
from django.utils.text import slugify
from django.db.models import Avg
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from policy import RuleError, split

from .models import Chapter, Language, RuleVersion, SettingChange, Role, Profile, Comment, CommentEvent, Genre, ModerationEvent, PolicyDecision, PolicyRule, Story
from . import config
from .moderation import reasons, rule_uses_ai
from .rbac import LOCKED, PERMISSIONS, permissions_of, role_of, role_permissions, side

# Only these tags/attributes survive. They match what the Quill toolbar can produce
# (bold, italic, size). Quill sizes are span classes like "ql-size-large".
ALLOWED_TAGS = {"p", "br", "strong", "em", "u", "span"}
ALLOWED_ATTRIBUTES = {"span": {"class"}, "p": {"class"}}
ALLOWED_COVER_TYPES = {"image/jpeg", "image/png", "image/webp"}

def check_image(value, what):
    """The same limits for covers and avatars."""
    limit = config.get("upload.max_image_mb")
    if value.size > limit * 1024 * 1024:
        raise serializers.ValidationError(f"The {what} must be {limit} MB or smaller.")
    if getattr(value, "content_type", None) not in ALLOWED_COVER_TYPES:
        raise serializers.ValidationError("Use a JPEG, PNG or WEBP image.")
    return value


class ProfileSerializer(serializers.ModelSerializer):
    avatar = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = Profile
        fields = ["nickname", "bio", "avatar"]

    def validate_avatar(self, value):
        return value and check_image(value, "avatar")

    def update(self, instance, validated_data):
        if "avatar" in validated_data:  # replaced or removed: delete the old file first
            instance.avatar.delete(save=False)
        return super().update(instance, validated_data)


class GenreSerializer(serializers.ModelSerializer):
    class Meta:
        model = Genre
        fields = ["id", "name", "slug"]


def check_name(serializer, name, model):
    """The same rules for the names of genres and languages."""
    name = " ".join(name.split())
    if not re.search(r"\w", name) or not re.fullmatch(r"[\w &'-]+", name):
        raise serializers.ValidationError("Use letters, numbers, spaces, hyphens or &.")
    others = model.objects.exclude(pk=serializer.instance.pk if serializer.instance else None)
    if any(other.lower() == name.lower() for other in others.values_list("name", flat=True)):
        raise serializers.ValidationError(f"This {model.__name__.lower()} already exists.")
    return name


class LanguageSerializer(serializers.ModelSerializer):
    story_count = serializers.SerializerMethodField()

    class Meta:
        model = Language
        fields = ["id", "name", "story_count"]

    def get_story_count(self, language):
        return language.stories.count()

    def validate_name(self, name):
        return check_name(self, name, Language)


class AdminGenreSerializer(serializers.ModelSerializer):
    story_count = serializers.SerializerMethodField()

    class Meta:
        model = Genre
        fields = ["id", "name", "slug", "story_count"]
        read_only_fields = ["slug"]  # made from the first name, and kept so that links keep working

    def get_story_count(self, genre):
        return genre.stories.count()

    def validate_name(self, name):
        return check_name(self, name, Genre)

    def create(self, validated_data):
        slug = base = slugify(validated_data["name"])[:27] or "genre"
        number = 2
        while Genre.objects.filter(slug=slug).exists():
            slug, number = f"{base}-{number}", number + 1
        return Genre.objects.create(slug=slug, **validated_data)


class SettingChangeSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.username", read_only=True, default=None)

    class Meta:
        model = SettingChange
        fields = ["id", "actor", "what", "old", "new", "created_at"]

class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ["username", "password"]

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)   # hashes the password


class UserTokenSerializer(TokenObtainPairSerializer):
    """Normal login. Refuses staff accounts."""
    def validate(self, attrs):
        data = super().validate(attrs)
        if self.user.is_staff:
            raise AuthenticationFailed("Admin accounts must use the admin login.")
        data["username"] = self.user.username
        return data


class AdminTokenSerializer(TokenObtainPairSerializer):
    """Admin login. Refuses non-staff accounts."""
    def validate(self, attrs):
        data = super().validate(attrs)
        if not self.user.is_staff:
            raise AuthenticationFailed("This account is not an admin.")
        data["username"] = self.user.username
        return data


class StorySerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(source="author.username", read_only=True)
    excerpt = serializers.SerializerMethodField()
    average_rating = serializers.SerializerMethodField()
    rating_count = serializers.SerializerMethodField()
    my_rating = serializers.SerializerMethodField()
    cover = serializers.ImageField(required=False, allow_null=True)
    genres = serializers.SlugRelatedField(many=True, slug_field="slug", queryset=Genre.objects.all(), required=False)
    genre_names = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    state = serializers.CharField(read_only=True)
    moderation_note = serializers.SerializerMethodField()
    suggested_genres = serializers.SerializerMethodField()
    analysing = serializers.SerializerMethodField()
    content = serializers.CharField(required=False)
    chapters = serializers.JSONField(required=False, write_only=True)  # [{"title": ..., "content": ...}]
    languages = serializers.PrimaryKeyRelatedField(many=True, queryset=Language.objects.all(), required=False)
    language_names = serializers.SerializerMethodField()
    chapter_count = serializers.SerializerMethodField()

    def get_language_names(self, obj):
        return [language.name for language in obj.languages.all()]

    def get_chapter_count(self, obj):
        return len(obj.chapters.all()) or 1

    def validate_chapters(self, chapters):
        limit = config.get("story.max_chapters")
        if not isinstance(chapters, list) or not chapters:
            raise serializers.ValidationError("A story needs at least one chapter.")
        if len(chapters) > limit:
            raise serializers.ValidationError(f"A story can have at most {limit} chapters.")
        cleaned = []
        for number, chapter in enumerate(chapters, 1):
            if not isinstance(chapter, dict):
                raise serializers.ValidationError("A chapter needs a title and a text.")
            title = str(chapter.get("title") or "").strip()
            if len(title) > 100:
                raise serializers.ValidationError(f"The title of chapter {number} is longer than 100 characters.")
            try:
                content = self.validate_content(str(chapter.get("content") or ""))
            except serializers.ValidationError:
                raise serializers.ValidationError(f"Chapter {number} is empty.")
            cleaned.append({"title": title, "content": content})
        return cleaned

    def validate_next_chapter_date(self, date):
        old = self.instance.next_chapter_date if self.instance else None
        if date and date != old and date < timezone.localdate():
            raise serializers.ValidationError("The date of the next chapter cannot be in the past.")
        return date

    def validate(self, attrs):
        chapters = attrs.get("chapters")
        if chapters:  # the full text is what the chapters say, titles included
            attrs["content"] = "".join(
                (f"<p><strong>{html.escape(c['title'])}</strong></p>" if c["title"] else "") + c["content"]
                for c in chapters)
        elif not self.instance and "content" not in attrs:
            raise serializers.ValidationError({"content": "This field is required."})
        status = attrs.get("status", self.instance.status if self.instance else Story.DONE)
        if status == Story.DONE:
            attrs["next_chapter_date"] = None  # a finished story has no next chapter
        return attrs

    def save_chapters(self, story, chapters, content_changed):
        """chapters: the new list. A plain "content" without chapters makes it one chapter again."""
        if chapters is None and not content_changed:
            return
        story.chapters.all().delete()
        Chapter.objects.bulk_create(Chapter(story=story, number=number, **chapter)
                                    for number, chapter in enumerate(chapters or [], 1))
        # forget what was loaded before, so the answer shows the new chapters
        getattr(story, "_prefetched_objects_cache", {}).pop("chapters", None)

    @transaction.atomic
    def create(self, validated_data):
        chapters = validated_data.pop("chapters", None)
        story = super().create(validated_data)
        self.save_chapters(story, chapters, False)
        return story

    def to_representation(self, story):
        data = super().to_representation(story)
        if self.parent is None:  # lists do not need every chapter
            data["chapters"] = [{"title": c.title, "content": c.content} for c in story.chapters.all()] \
                or [{"title": "", "content": story.content}]
        return data

    def get_suggested_genres(self, obj):
        request = self.context.get("request")
        return obj.suggested_genres if request and request.user == obj.author else []

    def get_analysing(self, obj):
        """True while the AI has not finished with this story. Only the author is told."""
        request = self.context.get("request")
        if not request or request.user != obj.author:
            return False
        return obj.jobs.filter(status__in=["pending", "running"]).exists()
    
    def validate_cover(self, value):
        if value is None:                       # None means "remove the cover"
            return value
        return check_image(value, "cover image")

    @transaction.atomic
    def update(self, instance, validated_data):
        if "cover" in validated_data:           # replaced or removed: delete the old file first
            instance.cover.delete(save=False)
        chapters = validated_data.pop("chapters", None)
        changed = "content" in validated_data and validated_data["content"] != instance.content
        story = super().update(instance, validated_data)
        self.save_chapters(story, chapters, changed)
        return story

    class Meta:
        model = Story
        fields = ["id", "title", "content", "cover", "status", "status_label", "genres", "genre_names",
                  "languages", "language_names", "chapters", "chapter_count", "next_chapter_date",
                  "author_username", "is_published", "in_review", "state", "checking", "analysing", "suggested_genres", "moderation_note", "created_at", "updated_at", "excerpt",
                  "average_rating", "rating_count", "my_rating"]
        read_only_fields = ["is_published", "in_review", "checking", "created_at", "updated_at"]
    
    def get_moderation_note(self, obj):
        """The admin's reason, or the author's answer. Only those two sides may read it."""
        request = self.context.get("request")
        user = request.user if request else None
        if obj.state not in ("in_review", "rejected") or not user or not (user.is_staff or user == obj.author):
            return ""
        last = obj.events.last()
        return last.note if last else ""

    def get_genre_names(self, obj):
        return [g.name for g in obj.genres.all()]

    def validate_content(self, value):
        clean = nh3.clean(value, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRIBUTES)
        text_only = html.unescape(nh3.clean(clean, tags=set())).strip()
        if not text_only:
            raise serializers.ValidationError("The story cannot be empty.")
        return clean

    def get_excerpt(self, obj):
        chapters = obj.chapters.all()  # the first chapter's text, without its title
        text = chapters[0].content if chapters else obj.content
        return html.unescape(nh3.clean(text, tags=set()))[:150]

    def get_average_rating(self, obj):
        avg = obj.ratings.aggregate(avg=Avg("value"))["avg"]
        return round(avg, 1) if avg else None

    def get_rating_count(self, obj):
        return obj.ratings.count()

    def get_my_rating(self, obj):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            rating = obj.ratings.filter(user=request.user).first()
            return rating.value if rating else None
        return None


class RatingSerializer(serializers.Serializer):
    value = serializers.IntegerField(min_value=1, max_value=5)
    
class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.ListField(child=serializers.ChoiceField(choices=list(PERMISSIONS)), required=False)
    locked = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ["id", "name", "staff", "permissions", "builtin", "locked"]
        read_only_fields = ["builtin"]

    def get_locked(self, role):
        return role.name == LOCKED

    def to_representation(self, role):
        return {**super().to_representation(role), "permissions": sorted(role_permissions(role))}

    def validate(self, attrs):
        role, me = self.instance, self.context["request"].user
        staff = role.staff if role else attrs.get("staff", False)
        if role:
            if role.name == LOCKED:
                raise serializers.ValidationError({"detail": "The admin role cannot be changed."})
            if role == role_of(me):
                raise serializers.ValidationError({"detail": "You cannot change your own role."})
            if attrs.get("staff", role.staff) != role.staff:
                raise serializers.ValidationError({"detail": "A role cannot change sides."})
            if role.builtin and attrs.get("name", role.name) != role.name:
                raise serializers.ValidationError({"detail": "A built-in role cannot be renamed."})
        if "permissions" in attrs:
            new = set(attrs["permissions"])
            if not new <= side(staff):
                raise serializers.ValidationError({"detail": "These permissions are for the other kind of account."})
            changed = new ^ (role_permissions(role) if role else set())
            if staff and not changed <= permissions_of(me):
                raise serializers.ValidationError({"detail": "You cannot change permissions that you do not have."})
            attrs["permissions"] = sorted(new)
        return attrs


class AdminUserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    story_count = serializers.SerializerMethodField()
    rating_count = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "role", "is_staff", "is_superuser",
                  "date_joined", "last_login", "story_count", "rating_count"]

    def get_role(self, obj):
        return role_of(obj).name

    def get_story_count(self, obj):
        return obj.stories.count()

    def get_rating_count(self, obj):
        return obj.ratings.count()


class AdminStorySerializer(StorySerializer):
    """Same as StorySerializer, but an admin may change is_published."""
    class Meta(StorySerializer.Meta):
        read_only_fields = ["in_review", "created_at", "updated_at"]

class PolicyRuleSerializer(serializers.ModelSerializer):
    """One rule. Its name is read from the text, which must be correct to be saved."""
    text = serializers.CharField(trim_whitespace=False)  # keep line numbers as the admin sees them

    class Meta:
        model = PolicyRule
        fields = ["id", "name", "text", "is_active"]
        read_only_fields = ["name"]

    def validate(self, attrs):
        if "text" not in attrs:  # only switching the rule on or off
            return attrs
        try:
            rules = split(attrs["text"])
        except RuleError as error:
            raise serializers.ValidationError({"text": str(error)})
        if len(rules) != 1:
            raise serializers.ValidationError({"text": "Write one rule at a time."})
        name = rules[0][0]
        if len(name) > 60:
            raise serializers.ValidationError({"text": "The rule name is longer than 60 characters."})
        others = PolicyRule.objects.exclude(pk=self.instance.pk if self.instance else None)
        if others.filter(name=name).exists():
            raise serializers.ValidationError({"text": f"There is already a rule called {name}."})
        attrs["name"] = name
        return attrs


class RuleVersionSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.username", read_only=True, default=None)

    class Meta:
        model = RuleVersion
        fields = ["id", "number", "text", "actor", "created_at"]


class PolicyDecisionSerializer(serializers.ModelSerializer):
    story_title = serializers.CharField(source="story.title", read_only=True)
    author_username = serializers.CharField(source="story.author.username", read_only=True)
    reviewed_by = serializers.CharField(source="reviewed_by.username", read_only=True, default=None)
    by_ai = serializers.SerializerMethodField()
    reasons = serializers.SerializerMethodField()
    source_title = serializers.CharField(source="source.title", read_only=True, default=None)

    def get_reasons(self, obj):
        return reasons(obj)

    comment_text = serializers.CharField(source="comment.text", read_only=True, default=None)
    comment_author = serializers.CharField(source="comment.author.username", read_only=True, default=None)

    def get_by_ai(self, obj):
        return rule_uses_ai(obj.winner)

    class Meta:
        model = PolicyDecision
        fields = ["id", "story", "story_title", "author_username", "actions", "winner", "matched",
                  "facts", "created_at", "outcome", "reviewed_by", "by_ai", "reasons", "source", "source_title",
                  "comment_text", "comment_author"]


class ModerationEventSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.username", read_only=True, default=None)

    class Meta:
        model = ModerationEvent
        fields = ["id", "action", "from_state", "to_state", "actor", "note", "created_at"]


def why_held(decision):
    if not decision:
        return None
    source = decision.source
    return {"rule": decision.winner, "facts": decision.facts, "matched": decision.matched,
            "actions": decision.actions, "by_ai": rule_uses_ai(decision.winner),
            "reasons": reasons(decision),
            "source": source and {"id": source.pk, "title": source.title, "author": source.author.username}}


class ReviewSerializer(StorySerializer):
    """A story waiting for review, with everything an admin needs to decide."""
    history = ModerationEventSerializer(source="events", many=True, read_only=True)
    held_by = serializers.SerializerMethodField()

    class Meta(StorySerializer.Meta):
        fields = StorySerializer.Meta.fields + ["history", "held_by"]

    def get_held_by(self, obj):
        return why_held(obj.decisions.filter(comment=None).first())  # newest first


class CommentSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(source="author.username", read_only=True)
    text = serializers.CharField()  # how long it may be is a setting, checked below
    reply_to_username = serializers.CharField(source="answered.author.username", read_only=True, default=None)
    note = serializers.SerializerMethodField()
    likes = serializers.SerializerMethodField()
    dislikes = serializers.SerializerMethodField()
    my_vote = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ["id", "story", "parent", "reply_to_username", "author_username", "text", "state", "note", "created_at",
                  "likes", "dislikes", "my_vote"]
        read_only_fields = ["story", "parent", "state"]

    def validate_text(self, text):
        limit = config.get("comment.max_length")
        if len(text) > limit:
            raise serializers.ValidationError(f"A comment can have at most {limit} characters.")
        return text

    # obj.votes.all() is loaded once for the whole list (prefetch_related in the view)
    def get_likes(self, obj):
        return sum(vote.value == 1 for vote in obj.votes.all())

    def get_dislikes(self, obj):
        return sum(vote.value == -1 for vote in obj.votes.all())

    def get_my_vote(self, obj):
        request = self.context.get("request")
        user_id = request.user.pk if request else None
        return next((vote.value for vote in obj.votes.all() if vote.user_id == user_id), None)

    def get_note(self, obj):
        """The reason of a rejection, for the writer only."""
        request = self.context.get("request")
        if obj.state != "rejected" or not request or request.user != obj.author:
            return ""
        last = obj.events.last()
        return last.note if last else ""


class VoteSerializer(serializers.Serializer):
    value = serializers.ChoiceField(choices=[1, -1])


class CommentEventSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.username", read_only=True, default=None)

    class Meta:
        model = CommentEvent
        fields = ["id", "action", "actor", "note", "created_at"]


class CommentReviewSerializer(CommentSerializer):
    story_title = serializers.CharField(source="story.title", read_only=True)
    history = CommentEventSerializer(source="events", many=True, read_only=True)
    held_by = serializers.SerializerMethodField()

    class Meta(CommentSerializer.Meta):
        fields = CommentSerializer.Meta.fields + ["story_title", "history", "held_by"]

    def get_held_by(self, obj):
        return why_held(obj.decisions.first())
