import html

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Avg, Count, F, Q
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework.permissions import AllowAny, IsAuthenticated
from policy import load, workflow
from policy.vocabulary import ACTIONS, EVENTS, FACTS

from . import copies, config, jobs, moderation, notify, recommender

from .dryrun import dry_run
from .pagination import Pages, paged
from .permissions import IsNormalUser
from .rbac import PERMISSIONS, author_can, can, permissions_of, role_of, role_permissions
from .models import Language, RuleVersion, Setting, SettingChange, Role, UserRole, Profile, Follow, Notification, Comment, CommentReport, CommentVote, Genre, PolicyDecision, PolicyRule, Rating, Story
from .serializers import (AdminStorySerializer, AdminTokenSerializer, AdminUserSerializer,
                          GenreSerializer, PolicyDecisionSerializer, PolicyRuleSerializer, RatingSerializer, RegisterSerializer,
                          StorySerializer, UserTokenSerializer,
                          ReviewSerializer, CommentSerializer, CommentReviewSerializer,
                          VoteSerializer, ProfileSerializer, RoleSerializer,
                          AdminGenreSerializer, LanguageSerializer, SettingChangeSerializer, RuleVersionSerializer)

class GenreListView(generics.ListAPIView):
    queryset = Genre.objects.all()
    serializer_class = GenreSerializer
    permission_classes = [AllowAny]

class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]


class UserTokenView(TokenObtainPairView):
    serializer_class = UserTokenSerializer


class AdminTokenView(TokenObtainPairView):
    serializer_class = AdminTokenSerializer


class StoryListCreateView(generics.ListCreateAPIView):
    serializer_class = StorySerializer
    permission_classes = [author_can("story.write")]
    pagination_class = Pages

    def get_queryset(self):
        params = self.request.query_params
        user = self.request.user

        # ?mine=1 -> the logged-in author's own stories, drafts included
        if params.get("mine") == "1":
            stories = Story.objects.filter(author=user) if user.is_authenticated else Story.objects.none()
        else:
            stories = Story.objects.public()
        stories = stories.select_related("author").prefetch_related("genres", "languages", "chapters")

        search = params.get("search", "").strip()
        if search:
            stories = stories.filter(Q(title__icontains=search) | Q(author__username__icontains=search))
        if params.get("genre"):
            stories = stories.filter(genres__slug=params["genre"])
        if params.get("language", "").isdigit():
            stories = stories.filter(languages=params["language"])
        if params.get("status") in ("draft", "coming_out", "done"):
            stories = stories.filter(status=params["status"])

        # popularity = number of ratings, then average rating, then newest
        stories = stories.annotate(num_ratings=Count("ratings", distinct=True),
                                   avg_rating=Avg("ratings__value"))
        if params.get("sort") == "popular":
            return stories.order_by("-num_ratings", F("avg_rating").desc(nulls_last=True), "-created_at", "-id")
        return stories.order_by("-created_at", "-id")

    def perform_create(self, serializer):
        with transaction.atomic():  # readers never see the story before it has been checked
            story = serializer.save(author=self.request.user)
            jobs.check_story(story)
        jobs.start()
        story.refresh_from_db()


class StoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StorySerializer
    permission_classes = [author_can("story.write")]
    http_method_names = ["get", "put", "delete", "head", "options"]   # matches the API contract
    
    def get_queryset(self):
        stories = Story.objects.select_related("author").prefetch_related("genres")
        public = Q(is_published=True, in_review=False, checking=False) & ~Q(status="draft")
        user = self.request.user
        if user.is_authenticated:
            return stories.filter(public | Q(author=user))   # authors also see their own drafts
        return stories.filter(public)

    def perform_update(self, serializer):
        with transaction.atomic():
            before = what_rules_read(serializer.instance)
            was_draft = serializer.instance.status == Story.DRAFT
            story = serializer.save()
            # Check again when a draft is published or the story itself changes.
            if was_draft or what_rules_read(story) != before:
                jobs.check_story(story)
            notify.followers_of_new_story(story)
        jobs.start()
        story.refresh_from_db()

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        if response.data["analysing"]:
            jobs.start()  # in case the server restarted while the check was waiting
        return response


def what_rules_read(story):
    return story.title, story.content, sorted(genre.id for genre in story.genres.all())


def profile_data(author, request):
    """The public card of an author, used by the author page and the Following page."""
    profile = Profile.objects.filter(user=author).first() or Profile(user=author)
    return {
        "username": author.username,
        **ProfileSerializer(profile, context={"request": request}).data,
        "date_joined": author.date_joined,
        "followers": author.followers.count(),
    }


def stories_of(author):
    return Story.objects.public().filter(author=author).order_by("-created_at", "-id")


def story_line(story):
    return {"id": story.id, "title": story.title, "status_label": story.get_status_display(),
            "created_at": story.created_at}


class AuthorProfileView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, username):
        author = get_object_or_404(User, username=username, is_staff=False)
        user = request.user
        return Response({
            **profile_data(author, request),
            "stories": paged(request, stories_of(author), story_line).data,
            "following": user.is_authenticated and author.followers.filter(follower=user).exists(),
        })


class MyProfileView(generics.RetrieveUpdateAPIView):
    """Read and change your own nickname, description and avatar."""
    serializer_class = ProfileSerializer
    permission_classes = [IsNormalUser]

    def get_object(self):
        return Profile.objects.get_or_create(user=self.request.user)[0]


class FollowView(APIView):
    """PUT follows an author, DELETE stops."""
    permission_classes = [can("author.follow")]

    def author(self, username):
        return get_object_or_404(User, username=username, is_staff=False)

    def answer(self, author, following):
        return Response({"following": following, "followers": author.followers.count()})

    def put(self, request, username):
        author = self.author(username)
        if author == request.user:
            raise ValidationError({"detail": "You cannot follow yourself."})
        Follow.objects.get_or_create(follower=request.user, author=author)
        return self.answer(author, True)

    def delete(self, request, username):
        author = self.author(username)
        Follow.objects.filter(follower=request.user, author=author).delete()
        return self.answer(author, False)


class FollowingView(APIView):
    """The authors you follow, the latest followed first."""
    permission_classes = [IsNormalUser]

    def get(self, request):
        follows = Follow.objects.filter(follower=request.user).select_related("author").order_by("-created_at", "-id")
        return paged(request, follows, lambda follow: {
            **profile_data(follow.author, request),
            "stories": [story_line(s) for s in stories_of(follow.author)[:3]],  # only the newest
        })


class NotificationListView(APIView):
    """GET: your notifications, newest first, and how many are unread. POST: mark all as read."""
    permission_classes = [IsNormalUser]

    def get(self, request):
        mine = Notification.objects.filter(user=request.user)
        response = paged(request, mine.values("id", "story", "text", "is_read", "created_at"), dict)
        response.data["unread"] = mine.filter(is_read=False).count()
        return response

    def post(self, request):
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RatingView(APIView):
    permission_classes = [can("story.rate")]

    def put(self, request, pk):
        story = get_object_or_404(Story.objects.public(), pk=pk)
        if story.author == request.user:
            return Response({"detail": "You cannot rate your own story."},
                            status=status.HTTP_403_FORBIDDEN)
        serializer = RatingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        Rating.objects.update_or_create(
            user=request.user, story=story,
            defaults={"value": serializer.validated_data["value"]},
        )
        return Response(StorySerializer(story, context={"request": request}).data)

    def delete(self, request, pk):
        deleted, _ = Rating.objects.filter(user=request.user, story_id=pk).delete()
        if not deleted:
            return Response({"detail": "No rating to delete."}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)
    
class SuggestionView(APIView):
    """POST {"genre": name, "accept": true or false}: the author answers an AI suggestion."""
    permission_classes = [can("story.write")]

    def post(self, request, pk):
        name = str(request.data.get("genre", ""))
        with transaction.atomic():
            story = get_object_or_404(Story.objects.select_for_update(), pk=pk, author=request.user)
            if name not in story.suggested_genres:
                raise ValidationError({"detail": "There is no such suggestion."})
            story.suggested_genres = [other for other in story.suggested_genres if other != name]
            story.save(update_fields=["suggested_genres"])
            genre = Genre.objects.filter(name=name).first()
            if str(request.data.get("accept", "")).lower() == "true" and genre:
                story.genres.add(genre)
                jobs.check_story(story)  # a rule may care about this genre
        jobs.start()
        story.refresh_from_db()
        return Response(StorySerializer(story, context={"request": request}).data)


class AdminUserListView(generics.ListAPIView):
    queryset = User.objects.order_by("id")
    serializer_class = AdminUserSerializer
    permission_classes = [can("user.manage")]
    pagination_class = Pages


class AdminUserDetailView(generics.RetrieveDestroyAPIView):
    queryset = User.objects.all()
    serializer_class = AdminUserSerializer
    permission_classes = [can("user.manage")]

    def destroy(self, request, *args, **kwargs):
        target = self.get_object()
        if target == request.user:
            return Response({"detail": "You cannot delete yourself."},
                            status=status.HTTP_403_FORBIDDEN)
        if target.is_superuser:
            return Response({"detail": "You cannot delete a superuser."},
                            status=status.HTTP_403_FORBIDDEN)
        if target.is_staff and not permissions_of(target) <= permissions_of(request.user):
            return Response({"detail": "This account has more permissions than you."},
                            status=status.HTTP_403_FORBIDDEN)
        # Sprint 6: clear the recommender cache here (their ratings disappear)
        return super().destroy(request, *args, **kwargs)


class AdminStoryListView(generics.ListAPIView):
    queryset = Story.objects.select_related("author").order_by("-created_at", "-id")
    serializer_class = AdminStorySerializer
    permission_classes = [can("story.manage")]
    pagination_class = Pages


class AdminStoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Story.objects.select_related("author")
    serializer_class = AdminStorySerializer
    permission_classes = [can("story.manage")]

    @transaction.atomic
    def perform_update(self, serializer):
        # Publish and Unpublish are moves of the state machine, so they are in the history.
        publish = serializer.validated_data.pop("is_published", None)
        story = serializer.save()
        if publish is not None and publish != story.is_published:
            moderation.move(story, "restore" if publish else "hide", workflow.ADMIN, self.request.user)
    
def move_or_400(story, action, role, request):
    try:
        moderation.move(story, action, role, request.user, str(request.data.get("note", "")))
    except workflow.NotAllowed as error:
        raise ValidationError({"detail": str(error)})


class AdminStoryReviewView(APIView):
    """POST approves or rejects a story that is waiting for review. Rejecting needs a "note"."""
    permission_classes = [can("review.decide")]
    action = "approve"

    @transaction.atomic
    def post(self, request, pk):
        story = get_object_or_404(Story.objects.select_for_update(), pk=pk)
        move_or_400(story, self.action, workflow.ADMIN, request)
        return Response(AdminStorySerializer(story, context={"request": request}).data)


class ResubmitView(APIView):
    """POST: the author sends a rejected story back to review."""
    permission_classes = [can("story.write")]

    @transaction.atomic
    def post(self, request, pk):
        story = get_object_or_404(Story.objects.select_for_update(), pk=pk, author=request.user)
        if story.status == Story.DRAFT:
            raise ValidationError({"detail": "Publish the draft before you send it back."})
        move_or_400(story, "resubmit", workflow.AUTHOR, request)
        return Response(StorySerializer(story, context={"request": request}).data)


class AdminReviewQueueView(generics.ListAPIView):
    """Stories waiting for a decision, the oldest first."""
    serializer_class = ReviewSerializer
    permission_classes = [can("review.decide")]

    def get_queryset(self):
        waiting = Story.objects.filter(in_review=True, is_published=True).exclude(status=Story.DRAFT)
        return waiting.select_related("author").order_by("updated_at")


class AdminStoryCompareView(APIView):
    """A held story next to the one it looks copied from, with the shared passages marked."""
    permission_classes = [can("review.decide")]

    def get(self, request, pk):
        story = get_object_or_404(Story, pk=pk)
        decision = story.decisions.filter(comment=None, source__isnull=False).first()
        if not decision:
            raise NotFound("There is no story to compare with.")
        return Response(copies.compare(story, decision.source))


def keep_version(rule, actor=None):
    """Add the rule's text to its history, unless it is already the newest entry."""
    newest = rule.versions.first()
    if not newest or newest.text != rule.text:
        RuleVersion.objects.create(rule=rule, number=newest.number + 1 if newest else 1,
                                   text=rule.text, actor=actor)


class AdminRuleListView(generics.ListCreateAPIView):
    queryset = PolicyRule.objects.all()
    serializer_class = PolicyRuleSerializer
    permission_classes = [can("policy.edit")]

    @transaction.atomic
    def perform_create(self, serializer):
        keep_version(serializer.save(), self.request.user)


class AdminRuleDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = PolicyRule.objects.all()
    serializer_class = PolicyRuleSerializer
    permission_classes = [can("policy.edit")]

    @transaction.atomic
    def perform_update(self, serializer):
        keep_version(serializer.instance)  # a rule from before there was a history
        keep_version(serializer.save(), self.request.user)


class AdminRuleVersionsView(generics.ListAPIView):
    serializer_class = RuleVersionSerializer
    permission_classes = [can("policy.edit")]

    def get_queryset(self):
        rule = get_object_or_404(PolicyRule, pk=self.kwargs["pk"])
        return rule.versions.select_related("actor")


class AdminRuleTestView(APIView):
    """POST tries a rule text on published stories or comments. Nothing is saved or changed."""
    permission_classes = [can("policy.edit")]

    def post(self, request):
        rule_id = str(request.data.get("id", ""))
        saved = PolicyRule.objects.filter(pk=rule_id).first() if rule_id.isdigit() else None
        serializer = PolicyRuleSerializer(saved, data={"text": request.data.get("text", "")})
        serializer.is_valid(raise_exception=True)
        rule = load(serializer.validated_data["text"])[0]
        return Response(dry_run(rule, replaces=saved.name if saved else None))


class AdminRuleCheckView(APIView):
    """POST checks a rule text without saving it. Send "id" when editing a saved rule."""
    permission_classes = [can("policy.edit")]

    def post(self, request):
        rule_id = str(request.data.get("id", ""))
        saved = PolicyRule.objects.filter(pk=rule_id).first() if rule_id.isdigit() else None
        serializer = PolicyRuleSerializer(saved, data={"text": request.data.get("text", "")})
        serializer.is_valid(raise_exception=True)
        return Response({"name": serializer.validated_data["name"]})


class AdminRuleWordsView(APIView):
    """The words a rule may use, so the page never has its own copy of the list."""
    permission_classes = [can("policy.edit")]

    def get(self, request):
        return Response({"events": sorted(EVENTS), "facts": FACTS, "actions": list(ACTIONS)})


class AdminDecisionListView(generics.ListAPIView):
    """The log, newest first."""
    serializer_class = PolicyDecisionSerializer
    permission_classes = [can("log.view")]
    pagination_class = Pages

    def get_queryset(self):
        return PolicyDecision.objects.select_related("story__author", "comment__author", "reviewed_by")


class CommentListView(generics.ListCreateAPIView):
    """The comments of one story. Writers also see their own held or hidden comments."""
    serializer_class = CommentSerializer
    permission_classes = [author_can("comment.write")]

    def story(self):
        visible = Q(is_published=True, in_review=False, checking=False) & ~Q(status="draft")
        if self.request.method == "GET" and self.request.user.is_authenticated:
            visible |= Q(author=self.request.user)
        return get_object_or_404(Story.objects.filter(visible), pk=self.kwargs["pk"])

    def get_queryset(self):
        # A reply is shown only while the comment above it is shown.
        visible = Q(state=workflow.PUBLIC) & (Q(parent=None) | Q(parent__state=workflow.PUBLIC))
        if self.request.user.is_authenticated:
            visible |= Q(author=self.request.user)
        comments = self.story().comments.filter(visible)
        return comments.select_related("author", "answered__author").prefetch_related("votes")

    def list(self, request, *args, **kwargs):
        """A page holds whole threads: comments, each with all its replies."""
        comments = self.get_queryset()
        threads = comments.filter(Q(parent=None) | ~Q(parent__in=comments))  # or a reply left alone
        pages = Pages()
        page = pages.paginate_queryset(threads, request)
        replies = comments.filter(parent__in=page)
        return pages.get_paginated_response(self.get_serializer([*page, *replies], many=True).data)

    def answered(self, story):
        """The comment named in "reply_to", or None for a new comment."""
        wanted = str(self.request.data.get("reply_to") or "")
        if not wanted:
            return None
        found = story.comments.filter(pk=wanted, state=workflow.PUBLIC).first() if wanted.isdigit() else None
        if found is None or (found.parent and found.parent.state != workflow.PUBLIC):
            raise ValidationError({"detail": "You cannot reply to that comment."})
        return found

    def perform_create(self, serializer):
        story = self.story()
        answered = self.answered(story)
        parent = answered and (answered.parent or answered)
        with transaction.atomic():
            comment = serializer.save(author=self.request.user, story=story, answered=answered, parent=parent)
            jobs.check_comment(comment)
        jobs.start()
        comment.refresh_from_db()


class CommentDetailView(generics.UpdateAPIView, generics.DestroyAPIView):
    """The writer edits or deletes a comment."""
    queryset = Comment.objects.select_related("author", "story")
    serializer_class = CommentSerializer
    http_method_names = ["put", "delete", "options"]

    def get_permissions(self):
        return [IsAuthenticated()]

    def check_object_permissions(self, request, comment):
        super().check_object_permissions(request, comment)
        if comment.author != request.user:
            self.permission_denied(request, message="This is not your comment.")

    def perform_update(self, serializer):
        if "comment.write" not in permissions_of(self.request.user):
            raise PermissionDenied("Your role does not allow writing comments.")
        if serializer.instance.state == workflow.REJECTED:
            raise ValidationError({"detail": "A rejected comment cannot be edited. Delete it and write a new one."})
        with transaction.atomic():
            comment = serializer.save()
            jobs.check_comment(comment)
        jobs.start()
        comment.refresh_from_db()


class AdminCommentDetailView(generics.DestroyAPIView):
    """An admin may delete any comment."""
    queryset = Comment.objects.all()
    permission_classes = [can("comment.delete_any")]


class CommentReportView(APIView):
    """One report for each reader. The report.create rules decide what happens."""
    permission_classes = [can("comment.report")]

    def post(self, request, pk):
        comment = get_object_or_404(Comment.objects.filter(state=workflow.PUBLIC), pk=pk)
        if comment.author == request.user:
            raise ValidationError({"detail": "You cannot report your own comment."})
        ai_facts = moderation.ai_facts("", jobs.as_html(comment.text), ["report.create"])
        with transaction.atomic():
            CommentReport.objects.get_or_create(comment=comment, user=request.user)
            moderation.check_comment(comment, "report.create", ai_facts)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CommentVoteView(APIView):
    """PUT gives a thumbs up or down (or changes it), DELETE takes it back."""
    permission_classes = [can("comment.vote")]

    def comment(self, pk):
        return get_object_or_404(Comment.objects.filter(state=workflow.PUBLIC), pk=pk)

    def answer(self, comment):
        return Response(CommentSerializer(comment, context={"request": self.request}).data)

    def put(self, request, pk):
        comment = self.comment(pk)
        if comment.author == request.user:
            raise ValidationError({"detail": "You cannot vote on your own comment."})
        serializer = VoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        CommentVote.objects.update_or_create(comment=comment, user=request.user,
                                             defaults={"value": serializer.validated_data["value"]})
        return self.answer(comment)

    def delete(self, request, pk):
        comment = self.comment(pk)
        CommentVote.objects.filter(comment=comment, user=request.user).delete()
        return self.answer(comment)


class AdminCommentQueueView(generics.ListAPIView):
    """Comments waiting for a decision, the oldest first."""
    queryset = Comment.objects.filter(state=workflow.IN_REVIEW).select_related("author", "story")
    serializer_class = CommentReviewSerializer
    permission_classes = [can("review.decide")]


class AdminCommentReviewView(APIView):
    """POST approves or rejects a held comment. Rejecting needs a "note"."""
    permission_classes = [can("review.decide")]
    action = "approve"

    @transaction.atomic
    def post(self, request, pk):
        comment = get_object_or_404(Comment.objects.select_for_update(), pk=pk)
        try:
            moderation.move_comment(comment, self.action, workflow.ADMIN, request.user,
                                    str(request.data.get("note", "")))
        except workflow.NotAllowed as error:
            raise ValidationError({"detail": str(error)})
        return Response(CommentReviewSerializer(comment, context={"request": request}).data)


class MeView(APIView):
    """Your role and what it allows. The pages use it to hide what you cannot do."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"role": role_of(request.user).name,
                         "permissions": sorted(permissions_of(request.user))})


class AdminPermissionListView(APIView):
    permission_classes = [can("role.manage")]

    def get(self, request):
        return Response([{"code": code, "label": label, "staff": staff}
                         for code, (label, staff) in PERMISSIONS.items()])


class AdminRoleListView(generics.ListCreateAPIView):
    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    permission_classes = [can("role.manage")]


class AdminRoleDetailView(generics.UpdateAPIView, generics.DestroyAPIView):
    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    permission_classes = [can("role.manage")]

    def perform_destroy(self, role):
        if role.builtin:
            raise ValidationError({"detail": "A built-in role cannot be deleted."})
        if role.assigned.exists():
            raise ValidationError({"detail": "People still have this role. Give them another one first."})
        role.delete()


class AdminUserRoleView(APIView):
    """PUT {"role": id} gives a person a role."""
    permission_classes = [can("role.manage")]

    def refuse(self, message):
        raise ValidationError({"detail": message})

    @transaction.atomic
    def put(self, request, pk):
        target = get_object_or_404(User.objects.select_for_update(), pk=pk)
        wanted = str(request.data.get("role", ""))
        role = Role.objects.filter(pk=wanted).first() if wanted.isdigit() else None
        mine = permissions_of(request.user)
        if role is None:
            self.refuse("Choose a role.")
        if target == request.user:
            self.refuse("You cannot change your own role.")
        if target.is_superuser:
            self.refuse("The role of a superuser cannot be changed.")
        if target.is_staff and not permissions_of(target) <= mine:
            self.refuse("This account has more permissions than you.")
        if role.staff and not role_permissions(role) <= mine:
            self.refuse("You cannot give permissions that you do not have.")
        if role.staff and not target.is_staff and (target.stories.exists() or target.comments.exists()):
            self.refuse("Staff accounts cannot be authors. Use an account without stories or comments.")
        target.is_staff = role.staff
        target.save(update_fields=["is_staff"])
        UserRole.objects.update_or_create(user=target, defaults={"role": role})
        return Response(AdminUserSerializer(target).data)


def record(request, what, old="", new=""):
    SettingChange.objects.create(actor=request.user, what=what, old=str(old), new=str(new))


class SettingsView(APIView):
    """The limits, for the pages that show them."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response(config.values())


class AdminSettingsView(APIView):
    """PUT {key: value, ...} changes settings. All values are checked before any is saved."""
    permission_classes = [can("settings.manage")]

    def get(self, request):
        now = config.values()
        return Response([{"key": key, "label": label, "value": now[key], "min": low, "max": high}
                         for key, (label, _, low, high) in config.SETTINGS.items()])

    @transaction.atomic
    def put(self, request):
        wanted, mistakes = {}, []
        for key, raw in request.data.items():
            if key not in config.SETTINGS:
                raise ValidationError({"detail": f"There is no setting called {key}."})
            label, _, low, high = config.SETTINGS[key]
            text = str(raw).strip()
            if not (text.isdecimal() and len(text) <= 6 and low <= int(text) <= high):
                mistakes.append(f"{label}: use a whole number from {low} to {high}.")
            else:
                wanted[key] = int(text)
        if mistakes:
            raise ValidationError({"detail": " ".join(mistakes)})
        before = config.values()
        for key, value in wanted.items():
            if value != before[key]:
                Setting.objects.update_or_create(key=key, defaults={"value": value})
                record(request, config.SETTINGS[key][0], before[key], value)
        recommender.clear_cache()
        return self.get(request)


class AdminSettingLogView(generics.ListAPIView):
    serializer_class = SettingChangeSerializer
    permission_classes = [can("settings.manage")]
    pagination_class = Pages

    def get_queryset(self):
        return SettingChange.objects.select_related("actor")


def refuse_if_rules_name(genre):
    """A rule such as story.genres CONTAINS "Horror" would silently stop working."""
    names = [r.name for r in PolicyRule.objects.all() if f'"{genre.name}"' in r.text]
    if names:
        raise ValidationError({"detail": f"These rules use this genre, change them first: {', '.join(names)}."})


class LanguageListView(generics.ListAPIView):
    queryset = Language.objects.all()
    serializer_class = LanguageSerializer
    permission_classes = [AllowAny]


class AdminLanguageListView(generics.ListCreateAPIView):
    queryset = Language.objects.all()
    serializer_class = LanguageSerializer
    permission_classes = [can("settings.manage")]

    def perform_create(self, serializer):
        record(self.request, "the language list", new=serializer.save().name)


class AdminLanguageDetailView(generics.UpdateAPIView, generics.DestroyAPIView):
    queryset = Language.objects.all()
    serializer_class = LanguageSerializer
    permission_classes = [can("settings.manage")]

    def perform_update(self, serializer):
        old = serializer.instance.name
        record(self.request, "a language name", old, serializer.save().name)

    def perform_destroy(self, language):
        if language.stories.exists():
            raise ValidationError({"detail": "Stories use this language, so it cannot be deleted. You can rename it."})
        record(self.request, "the language list", old=language.name)
        language.delete()


class AdminGenreListView(generics.ListCreateAPIView):
    queryset = Genre.objects.all()
    serializer_class = AdminGenreSerializer
    permission_classes = [can("settings.manage")]

    def perform_create(self, serializer):
        record(self.request, "the genre list", new=serializer.save().name)


class AdminGenreDetailView(generics.UpdateAPIView, generics.DestroyAPIView):
    queryset = Genre.objects.all()
    serializer_class = AdminGenreSerializer
    permission_classes = [can("settings.manage")]

    def perform_update(self, serializer):
        old = serializer.instance.name
        if serializer.validated_data.get("name", old) != old:
            refuse_if_rules_name(serializer.instance)
            record(self.request, "a genre name", old, serializer.save().name)

    def perform_destroy(self, genre):
        if genre.stories.exists():
            raise ValidationError({"detail": "Stories use this genre, so it cannot be deleted. You can rename it."})
        refuse_if_rules_name(genre)
        record(self.request, "the genre list", old=genre.name)
        genre.delete()


class RecommendationView(APIView):
    permission_classes = [IsNormalUser]

    def get(self, request):
        mode, ids, ratings_given = recommender.recommend_for(request.user)
        found = Story.objects.public().filter(id__in=ids).select_related("author").prefetch_related("genres")
        by_id = {s.id: s for s in found}
        ordered = [by_id[i] for i in ids if i in by_id]
        data = StorySerializer(ordered, many=True, context={"request": request}).data
        return Response({"mode": mode, "ratings_given": ratings_given, "results": data})