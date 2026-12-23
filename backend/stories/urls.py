from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

urlpatterns = [
    path("auth/register/", views.RegisterView.as_view()),
    path("auth/token/", views.UserTokenView.as_view()),
    path("auth/token/refresh/", TokenRefreshView.as_view()),
    path("admin/auth/token/", views.AdminTokenView.as_view()),
    path("stories/", views.StoryListCreateView.as_view()),
    path("stories/<int:pk>/", views.StoryDetailView.as_view()),
    path("stories/<int:pk>/rating/", views.RatingView.as_view()),
    path("authors/<str:username>/", views.AuthorProfileView.as_view()),
    path("admin/users/", views.AdminUserListView.as_view()),
    path("admin/users/<int:pk>/", views.AdminUserDetailView.as_view()),
    path("admin/stories/", views.AdminStoryListView.as_view()),
    path("admin/stories/<int:pk>/", views.AdminStoryDetailView.as_view()),
    path("admin/stories/<int:pk>/approve/", views.AdminStoryReviewView.as_view(action="approve")),
    path("admin/stories/<int:pk>/reject/", views.AdminStoryReviewView.as_view(action="reject")),
    path("admin/rules/", views.AdminRuleListView.as_view()),
    path("admin/rules/<int:pk>/", views.AdminRuleDetailView.as_view()),
    path("admin/rules/check/", views.AdminRuleCheckView.as_view()),
    path("admin/rules/words/", views.AdminRuleWordsView.as_view()),
    path("admin/decisions/", views.AdminDecisionListView.as_view()),
    path("admin/reviews/", views.AdminReviewQueueView.as_view()),
    path("stories/<int:pk>/resubmit/", views.ResubmitView.as_view()),
    path("stories/<int:pk>/comments/", views.CommentListView.as_view()),
    path("comments/<int:pk>/", views.CommentDetailView.as_view()),
    path("comments/<int:pk>/vote/", views.CommentVoteView.as_view()),
    path("comments/<int:pk>/report/", views.CommentReportView.as_view()),
    path("admin/comments/reviews/", views.AdminCommentQueueView.as_view()),
    path("admin/comments/<int:pk>/", views.AdminCommentDetailView.as_view()),
    path("admin/comments/<int:pk>/approve/", views.AdminCommentReviewView.as_view(action="approve")),
    path("admin/comments/<int:pk>/reject/", views.AdminCommentReviewView.as_view(action="reject")),
    path("genres/", views.GenreListView.as_view()),
    path("recommendations/", views.RecommendationView.as_view()),
]