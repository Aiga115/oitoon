import html

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Avg, Count, F, Q
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from policy import workflow
from policy.vocabulary import ACTIONS, EVENTS, FACTS

from . import moderation, notify, recommender

from .permissions import IsAuthorOrReadOnly, IsNormalUser
from .models import Profile, Follow, Notification, Comment, CommentReport, CommentVote, Genre, PolicyDecision, PolicyRule, Rating, Story
from .serializers import (AdminStorySerializer, AdminTokenSerializer, AdminUserSerializer,
                          GenreSerializer, PolicyDecisionSerializer, PolicyRuleSerializer, RatingSerializer, RegisterSerializer,
                          StorySerializer, UserTokenSerializer,
                          ReviewSerializer, CommentSerializer, CommentReviewSerializer,
                          VoteSerializer, ProfileSerializer)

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
    permission_classes = [IsAuthorOrReadOnly]

    def get_queryset(self):
        params = self.request.query_params
        user = self.request.user

        # ?mine=1 -> the logged-in author's own stories, drafts included
        if params.get("mine") == "1":
            stories = Story.objects.filter(author=user) if user.is_authenticated else Story.objects.none()
        else:
            stories = Story.objects.public()
        stories = stories.select_related("author").prefetch_related("genres")

        search = params.get("search", "").strip()
        if search:
            stories = stories.filter(Q(title__icontains=search) | Q(author__username__icontains=search))
        if params.get("genre"):
            stories = stories.filter(genres__slug=params["genre"])
        if params.get("status") in ("draft", "coming_out", "done"):
            stories = stories.filter(status=params["status"])

        # popularity = number of ratings, then average rating, then newest
        stories = stories.annotate(num_ratings=Count("ratings", distinct=True),
                                   avg_rating=Avg("ratings__value"))
        if params.get("sort") == "popular":
            return stories.order_by("-num_ratings", F("avg_rating").desc(nulls_last=True), "-created_at")
        return stories.order_by("-created_at")

    def perform_create(self, serializer):
        ai_facts = ask_ai(serializer)
        with transaction.atomic():  # readers never see the story before the rules have run
            story = serializer.save(author=self.request.user)
            if story.status != Story.DRAFT:
                moderation.check_publication(story, ai_facts)
                notify.followers_of_new_story(story)


class StoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StorySerializer
    permission_classes = [IsAuthorOrReadOnly]
    http_method_names = ["get", "put", "delete", "head", "options"]   # matches the API contract
    
    def get_queryset(self):
        stories = Story.objects.select_related("author").prefetch_related("genres")
        public = Q(is_published=True, in_review=False) & ~Q(status="draft")
        user = self.request.user
        if user.is_authenticated:
            return stories.filter(public | Q(author=user))   # authors also see their own drafts
        return stories.filter(public)

    def perform_update(self, serializer):
        ai_facts = ask_ai(serializer)
        with transaction.atomic():
            before = what_rules_read(serializer.instance)
            was_draft = serializer.instance.status == Story.DRAFT
            story = serializer.save()
            # Check again when a draft is published or the story itself changes.
            if story.status != Story.DRAFT and (was_draft or what_rules_read(story) != before):
                moderation.check_publication(story, ai_facts)
            notify.followers_of_new_story(story)


def ask_ai(serializer):
    """The AI check for the text that is about to be saved. Drafts are never sent."""
    def new(field, default=""):
        return serializer.validated_data.get(field, getattr(serializer.instance, field, default))
    if new("status", Story.DRAFT) == Story.DRAFT:
        return {}
    return moderation.ai_facts(new("title"), new("content"))


def what_rules_read(story):
    return story.title, story.content, sorted(genre.id for genre in story.genres.all())


def profile_data(author, request):
    """The public card of an author, used by the author page and the Following page."""
    profile = Profile.objects.filter(user=author).first() or Profile(user=author)
    stories = Story.objects.public().filter(author=author).order_by("-created_at")
    return {
        "username": author.username,
        **ProfileSerializer(profile, context={"request": request}).data,
        "date_joined": author.date_joined,
        "followers": author.followers.count(),
        "stories": [{"id": s.id, "title": s.title, "status_label": s.get_status_display(),
                     "created_at": s.created_at} for s in stories],
    }


class AuthorProfileView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, username):
        author = get_object_or_404(User, username=username, is_staff=False)
        user = request.user
        return Response({
            **profile_data(author, request),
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
    permission_classes = [IsNormalUser]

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
        follows = Follow.objects.filter(follower=request.user).select_related("author").order_by("-created_at")
        return Response([profile_data(f.author, request) for f in follows])


class NotificationListView(APIView):
    """GET: your latest notifications and how many are unread. POST: mark all as read."""
    permission_classes = [IsNormalUser]

    def get(self, request):
        mine = Notification.objects.filter(user=request.user)
        return Response({
            "unread": mine.filter(is_read=False).count(),
            "items": list(mine.values("id", "story", "text", "is_read", "created_at")[:50]),
        })

    def post(self, request):
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RatingView(APIView):
    permission_classes = [IsNormalUser]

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
    
class AdminUserListView(generics.ListAPIView):
    queryset = User.objects.order_by("id")
    serializer_class = AdminUserSerializer
    permission_classes = [IsAdminUser]


class AdminUserDetailView(generics.RetrieveDestroyAPIView):
    queryset = User.objects.all()
    serializer_class = AdminUserSerializer
    permission_classes = [IsAdminUser]

    def destroy(self, request, *args, **kwargs):
        target = self.get_object()
        if target == request.user:
            return Response({"detail": "You cannot delete yourself."},
                            status=status.HTTP_403_FORBIDDEN)
        if target.is_superuser:
            return Response({"detail": "You cannot delete a superuser."},
                            status=status.HTTP_403_FORBIDDEN)
        # Sprint 6: clear the recommender cache here (their ratings disappear)
        return super().destroy(request, *args, **kwargs)


class AdminStoryListView(generics.ListAPIView):
    queryset = Story.objects.select_related("author").order_by("-created_at")
    serializer_class = AdminStorySerializer
    permission_classes = [IsAdminUser]


class AdminStoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Story.objects.select_related("author")
    serializer_class = AdminStorySerializer
    permission_classes = [IsAdminUser]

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
    permission_classes = [IsAdminUser]
    action = "approve"

    @transaction.atomic
    def post(self, request, pk):
        story = get_object_or_404(Story.objects.select_for_update(), pk=pk)
        move_or_400(story, self.action, workflow.ADMIN, request)
        return Response(AdminStorySerializer(story, context={"request": request}).data)


class ResubmitView(APIView):
    """POST: the author sends a rejected story back to review."""
    permission_classes = [IsNormalUser]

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
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        waiting = Story.objects.filter(in_review=True, is_published=True).exclude(status=Story.DRAFT)
        return waiting.select_related("author").order_by("updated_at")


class AdminRuleListView(generics.ListCreateAPIView):
    queryset = PolicyRule.objects.all()
    serializer_class = PolicyRuleSerializer
    permission_classes = [IsAdminUser]


class AdminRuleDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = PolicyRule.objects.all()
    serializer_class = PolicyRuleSerializer
    permission_classes = [IsAdminUser]


class AdminRuleCheckView(APIView):
    """POST checks a rule text without saving it. Send "id" when editing a saved rule."""
    permission_classes = [IsAdminUser]

    def post(self, request):
        rule_id = str(request.data.get("id", ""))
        saved = PolicyRule.objects.filter(pk=rule_id).first() if rule_id.isdigit() else None
        serializer = PolicyRuleSerializer(saved, data={"text": request.data.get("text", "")})
        serializer.is_valid(raise_exception=True)
        return Response({"name": serializer.validated_data["name"]})


class AdminRuleWordsView(APIView):
    """The words a rule may use, so the page never has its own copy of the list."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"events": sorted(EVENTS), "facts": FACTS, "actions": list(ACTIONS)})


class AdminDecisionListView(generics.ListAPIView):
    """The log, newest first."""
    serializer_class = PolicyDecisionSerializer
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        return PolicyDecision.objects.select_related("story__author", "comment__author", "reviewed_by")[:100]


class CommentListView(generics.ListCreateAPIView):
    """The comments of one story. Writers also see their own held or hidden comments."""
    serializer_class = CommentSerializer
    permission_classes = [IsAuthorOrReadOnly]

    def story(self):
        visible = Q(is_published=True, in_review=False) & ~Q(status="draft")
        if self.request.method == "GET" and self.request.user.is_authenticated:
            visible |= Q(author=self.request.user)
        return get_object_or_404(Story.objects.filter(visible), pk=self.kwargs["pk"])

    def get_queryset(self):
        visible = Q(state=workflow.PUBLIC)
        if self.request.user.is_authenticated:
            visible |= Q(author=self.request.user)
        return self.story().comments.filter(visible).select_related("author").prefetch_related("votes")

    def perform_create(self, serializer):
        story = self.story()
        ai_facts = moderation.ai_facts("", as_html(serializer.validated_data["text"]), ["comment.create"])
        with transaction.atomic():
            comment = serializer.save(author=self.request.user, story=story)
            moderation.check_comment(comment, "comment.create", ai_facts)


def as_html(text):
    """A comment is plain text. The AI check reads HTML, so each line becomes a paragraph."""
    return "".join(f"<p>{html.escape(line)}</p>" for line in text.splitlines())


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
        if serializer.instance.state == workflow.REJECTED:
            raise ValidationError({"detail": "A rejected comment cannot be edited. Delete it and write a new one."})
        ai_facts = moderation.ai_facts("", as_html(serializer.validated_data["text"]), ["comment.create"])
        with transaction.atomic():
            comment = serializer.save()
            moderation.check_comment(comment, "comment.create", ai_facts)


class AdminCommentDetailView(generics.DestroyAPIView):
    """An admin may delete any comment."""
    queryset = Comment.objects.all()
    permission_classes = [IsAdminUser]


class CommentReportView(APIView):
    """One report for each reader. The report.create rules decide what happens."""
    permission_classes = [IsNormalUser]

    def post(self, request, pk):
        comment = get_object_or_404(Comment.objects.filter(state=workflow.PUBLIC), pk=pk)
        if comment.author == request.user:
            raise ValidationError({"detail": "You cannot report your own comment."})
        ai_facts = moderation.ai_facts("", as_html(comment.text), ["report.create"])
        with transaction.atomic():
            CommentReport.objects.get_or_create(comment=comment, user=request.user)
            moderation.check_comment(comment, "report.create", ai_facts)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CommentVoteView(APIView):
    """PUT gives a thumbs up or down (or changes it), DELETE takes it back."""
    permission_classes = [IsNormalUser]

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
    permission_classes = [IsAdminUser]


class AdminCommentReviewView(APIView):
    """POST approves or rejects a held comment. Rejecting needs a "note"."""
    permission_classes = [IsAdminUser]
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


class RecommendationView(APIView):
    permission_classes = [IsNormalUser]

    def get(self, request):
        mode, ids, ratings_given = recommender.recommend_for(request.user)
        found = Story.objects.public().filter(id__in=ids).select_related("author").prefetch_related("genres")
        by_id = {s.id: s for s in found}
        ordered = [by_id[i] for i in ids if i in by_id]
        data = StorySerializer(ordered, many=True, context={"request": request}).data
        return Response({"mode": mode, "ratings_given": ratings_given, "results": data})