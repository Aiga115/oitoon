from django.utils import timezone
from datetime import timedelta
import json
import unittest
from django.contrib.auth.models import User
from rest_framework.test import APITestCase

import ai
from . import jobs, recommender, textsim
from .models import Chapter, Language, AiJob, Setting, Comment, PolicyDecision, RuleVersion, Genre, PolicyRule, Role, AiScore, Notification, Comment, Genre, PolicyDecision, PolicyRule, Rating, Story
import io
import tempfile
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

import pandas as pd
from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings   # (keep override_settings)

from .recommender import CACHE_KEY, score_candidates, similarity_from_ratings

class BaseTest(APITestCase):
    """Builds the same small world before every test (the test database is empty each time)."""

    def setUp(self):
        self.anna = User.objects.create_user("anna", password="secret1234")
        self.ben = User.objects.create_user("ben", password="secret1234")
        self.admin = User.objects.create_user("mod1", password="secret1234", is_staff=True)
        self.root = User.objects.create_superuser("root", password="secret1234")
        self.story = Story.objects.create(author=self.anna, title="Anna story", content="<p>Hello</p>")

    def login_as(self, user):
        self.client.force_authenticate(user=user)   # pretends this user sent a valid token


class AuthTests(BaseTest):
    def test_register_hashes_password(self):
        r = self.client.post("/api/auth/register/", {"username": "carl", "password": "secret1234"})
        self.assertEqual(r.status_code, 201)
        carl = User.objects.get(username="carl")
        self.assertNotEqual(carl.password, "secret1234")
        self.assertTrue(carl.check_password("secret1234"))

    def test_user_login_returns_tokens(self):
        r = self.client.post("/api/auth/token/", {"username": "anna", "password": "secret1234"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.data)
        self.assertIn("refresh", r.data)

    def test_admin_cannot_use_user_login(self):
        r = self.client.post("/api/auth/token/", {"username": "mod1", "password": "secret1234"})
        self.assertEqual(r.status_code, 401)

    def test_user_cannot_use_admin_login(self):
        r = self.client.post("/api/admin/auth/token/", {"username": "anna", "password": "secret1234"})
        self.assertEqual(r.status_code, 401)

    def test_admin_login_works_for_staff(self):
        r = self.client.post("/api/admin/auth/token/", {"username": "mod1", "password": "secret1234"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.data)


class StoryTests(BaseTest):
    def test_create_story_needs_login(self):
        r = self.client.post("/api/stories/", {"title": "T", "content": "<p>x</p>"})
        self.assertEqual(r.status_code, 401)

    def test_create_story_strips_script(self):
        self.login_as(self.anna)
        r = self.client.post("/api/stories/", {
            "title": "T",
            "content": "<p>Hi<script>alert(1)</script><strong>bold</strong></p>",
        })
        self.assertEqual(r.status_code, 201)
        self.assertNotIn("<script", r.data["content"])
        self.assertIn("<strong>bold</strong>", r.data["content"])

    def test_admin_cannot_create_story(self):
        self.login_as(self.admin)
        r = self.client.post("/api/stories/", {"title": "T", "content": "<p>x</p>"})
        self.assertEqual(r.status_code, 403)

    def test_only_owner_can_edit_or_delete(self):
        url = f"/api/stories/{self.story.id}/"
        data = {"title": "Changed", "content": "<p>New</p>"}
        self.login_as(self.ben)
        self.assertEqual(self.client.put(url, data).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.login_as(self.anna)
        self.assertEqual(self.client.put(url, data).status_code, 200)
        self.story.refresh_from_db()
        self.assertEqual(self.story.title, "Changed")

    def test_unpublished_story_hidden_from_public_list(self):
        Story.objects.create(author=self.anna, title="Secret", content="<p>x</p>", is_published=False)
        titles = [s["title"] for s in self.client.get("/api/stories/").data["results"]]
        self.assertIn("Anna story", titles)
        self.assertNotIn("Secret", titles)


class RatingTests(BaseTest):
    def setUp(self):
        super().setUp()
        self.url = f"/api/stories/{self.story.id}/rating/"

    def test_rate_and_change_rating(self):
        self.login_as(self.ben)
        self.assertEqual(self.client.put(self.url, {"value": 4}).status_code, 200)
        self.assertEqual(self.client.put(self.url, {"value": 5}).status_code, 200)
        self.assertEqual(Rating.objects.count(), 1)       # changed, not duplicated
        self.assertEqual(Rating.objects.get().value, 5)

    def test_cannot_rate_own_story(self):
        self.login_as(self.anna)
        self.assertEqual(self.client.put(self.url, {"value": 5}).status_code, 403)
        self.assertEqual(Rating.objects.count(), 0)

    def test_rating_out_of_range_rejected(self):
        self.login_as(self.ben)
        self.assertEqual(self.client.put(self.url, {"value": 6}).status_code, 400)

    def test_remove_rating(self):
        self.login_as(self.ben)
        self.client.put(self.url, {"value": 3})
        self.assertEqual(self.client.delete(self.url).status_code, 204)
        self.assertEqual(self.client.delete(self.url).status_code, 404)


class AdminApiTests(BaseTest):
    def test_normal_user_blocked_from_admin_api(self):
        self.login_as(self.ben)
        self.assertEqual(self.client.get("/api/admin/users/").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/stories/").status_code, 403)

    def test_user_list_never_contains_password(self):
        self.login_as(self.admin)
        r = self.client.get("/api/admin/users/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 4)
        for item in r.data["results"]:
            self.assertNotIn("password", item)

    def test_admin_cannot_delete_self_or_superuser(self):
        self.login_as(self.admin)
        self.assertEqual(self.client.delete(f"/api/admin/users/{self.admin.id}/").status_code, 403)
        self.assertEqual(self.client.delete(f"/api/admin/users/{self.root.id}/").status_code, 403)
        self.assertEqual(self.client.delete(f"/api/admin/users/{self.ben.id}/").status_code, 204)
        self.assertFalse(User.objects.filter(username="ben").exists())

    def test_admin_can_unpublish_story(self):
        self.login_as(self.admin)
        r = self.client.patch(f"/api/admin/stories/{self.story.id}/", {"is_published": False})
        self.assertEqual(r.status_code, 200)
        # the public no longer sees it...
        self.client.force_authenticate(user=None)
        titles = [s["title"] for s in self.client.get("/api/stories/").data["results"]]
        self.assertNotIn("Anna story", titles)
        # ...but the admin list still does
        self.login_as(self.admin)
        ids = [s["id"] for s in self.client.get("/api/admin/stories/").data["results"]]
        self.assertIn(self.story.id, ids)
        
def make_image(name="cover.png"):
    """A tiny real PNG made in memory."""
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), "navy").save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())     # test uploads go to a temp folder, not your media/
class CoverTests(BaseTest):
    def post_story(self, cover):
        return self.client.post("/api/stories/", {"title": "T", "content": "<p>x</p>", "cover": cover},
                                format="multipart")

    def test_upload_cover(self):
        self.login_as(self.anna)
        r = self.post_story(make_image())
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.data["cover"].endswith(".png"))

    def test_fake_image_rejected(self):
        self.login_as(self.anna)
        fake = SimpleUploadedFile("fake.png", b"this is not an image", content_type="image/png")
        self.assertEqual(self.post_story(fake).status_code, 400)

    def test_too_large_cover_rejected(self):
        self.login_as(self.anna)
        with patch("stories.serializers.config.get", return_value=0):      # pretend the limit is 0 MB
            self.assertEqual(self.post_story(make_image()).status_code, 400)

    def test_remove_cover(self):
        self.login_as(self.anna)
        story_id = self.post_story(make_image()).data["id"]
        r = self.client.put(f"/api/stories/{story_id}/", {"title": "T", "content": "<p>x</p>", "cover": ""},
                            format="multipart")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.data["cover"])
        
class DiscoveryTests(BaseTest):
    def setUp(self):
        super().setUp()
        self.fantasy = Genre.objects.get(slug="fantasy")
        self.horror = Genre.objects.get(slug="horror")
        self.story.genres.add(self.fantasy)                         # "Anna story", status done
        self.dark = Story.objects.create(author=self.ben, title="Dark Night",
                                         content="<p>x</p>", status="coming_out")
        self.dark.genres.add(self.horror, self.fantasy)
        self.draft = Story.objects.create(author=self.ben, title="Hidden Draft",
                                          content="<p>x</p>", status="draft")

    def titles(self, query=""):
        return [s["title"] for s in self.client.get("/api/stories/" + query).data["results"]]

    # --- genres ---
    def test_only_listed_genres_exist(self):
        slugs = [g["slug"] for g in self.client.get("/api/genres/").data]
        self.assertEqual(slugs, ["fantasy", "horror", "romcom", "action",
                                 "slice-of-life", "superhero", "sci-fi", "drama"])

    def test_unknown_genre_rejected(self):
        self.login_as(self.anna)
        r = self.client.post("/api/stories/", {"title": "T", "content": "<p>x</p>", "genres": ["western"]})
        self.assertEqual(r.status_code, 400)

    def test_story_with_several_genres(self):
        self.login_as(self.anna)
        r = self.client.post("/api/stories/", {"title": "T", "content": "<p>x</p>",
                                               "genres": ["sci-fi", "drama"], "status": "coming_out"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(sorted(r.data["genres"]), ["drama", "sci-fi"])
        self.assertEqual(r.data["status"], "coming_out")

    # --- drafts ---
    def test_drafts_are_not_public(self):
        self.assertNotIn("Hidden Draft", self.titles())

    def test_mine_shows_drafts_only_to_their_author(self):
        self.login_as(self.ben)
        self.assertIn("Hidden Draft", self.titles("?mine=1"))
        self.login_as(self.anna)
        self.assertNotIn("Hidden Draft", self.titles("?mine=1"))

    def test_draft_page_only_for_author(self):
        url = f"/api/stories/{self.draft.id}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.login_as(self.anna)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.login_as(self.ben)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_publish_a_draft(self):
        self.login_as(self.ben)
        r = self.client.put(f"/api/stories/{self.draft.id}/",
                            {"title": "Hidden Draft", "content": "<p>x</p>", "status": "done"})
        self.assertEqual(r.status_code, 200)
        self.client.force_authenticate(user=None)
        self.assertIn("Hidden Draft", self.titles())

    def test_cannot_rate_a_draft(self):
        self.login_as(self.anna)
        r = self.client.put(f"/api/stories/{self.draft.id}/rating/", {"value": 4})
        self.assertEqual(r.status_code, 404)

    # --- search, filters, popularity ---
    def test_search_by_title_and_author(self):
        self.assertEqual(self.titles("?search=dark"), ["Dark Night"])
        self.assertEqual(self.titles("?search=anna"), ["Anna story"])

    def test_filter_by_genre(self):
        self.assertEqual(self.titles("?genre=horror"), ["Dark Night"])
        self.assertCountEqual(self.titles("?genre=fantasy"), ["Anna story", "Dark Night"])

    def test_filter_by_status(self):
        self.assertEqual(self.titles("?status=done"), ["Anna story"])
        self.assertEqual(self.titles("?status=coming_out"), ["Dark Night"])

    def test_sort_by_popularity(self):
        Rating.objects.create(user=self.ben, story=self.story, value=4)
        Rating.objects.create(user=self.root, story=self.story, value=5)
        self.assertEqual(self.titles(), ["Dark Night", "Anna story"])
        self.assertEqual(self.titles("?sort=popular"), ["Anna story", "Dark Night"])
        
def ratings_frame(rows):
    """(reader, story, value) tuples -> DataFrame, like the one built from the database."""
    return pd.DataFrame(rows, columns=["user_id", "story_id", "value"])


# The tiny matrix. Both readers have average 3, so after centring:
#   r1: +2 -2 +2 -2      r2: +1 -1 +1 -1
# Stories 1 and 3 move together, stories 1 and 2 move in opposite directions.
TINY = [
    ("r1", 1, 5), ("r1", 2, 1), ("r1", 3, 5), ("r1", 4, 1),
    ("r2", 1, 4), ("r2", 2, 2), ("r2", 3, 4), ("r2", 4, 2),
]


class SimilarityTests(SimpleTestCase):          # no database needed
    def test_same_direction_is_plus_one_and_opposite_is_minus_one(self):
        sim = similarity_from_ratings(ratings_frame(TINY))
        self.assertAlmostEqual(sim.loc[1, 3], 1.0)      # (2*2 + 1*1) / (sqrt5 * sqrt5)
        self.assertAlmostEqual(sim.loc[1, 2], -1.0)     # (2*-2 + 1*-1) / (sqrt5 * sqrt5)
        self.assertAlmostEqual(sim.loc[2, 4], 1.0)

    def test_a_story_is_not_similar_to_itself(self):
        sim = similarity_from_ratings(ratings_frame(TINY))
        self.assertEqual(sim.loc[1, 1], 0.0)

    def test_pair_with_one_shared_rater_is_ignored(self):
        rows = TINY + [("r3", 1, 5), ("r3", 5, 1)]       # only r3 rated story 5, together with story 1
        sim = similarity_from_ratings(ratings_frame(rows))
        self.assertEqual(sim.loc[1, 5], 0.0)             # would be -1 if one shared rater were enough

    def test_reader_who_rates_everything_the_same_has_no_influence(self):
        rows = TINY + [("r4", 1, 5), ("r4", 2, 5), ("r4", 3, 5), ("r4", 4, 5)]
        sim = similarity_from_ratings(ratings_frame(rows))
        self.assertAlmostEqual(sim.loc[1, 3], 1.0)
        self.assertAlmostEqual(sim.loc[1, 2], -1.0)

    def test_scores_for_a_reader(self):
        sim = similarity_from_ratings(ratings_frame(TINY))
        # reader rated story 1 = 5 and story 2 = 1: average 3, so +2 and -2
        scores = score_candidates(sim, {1: 5, 2: 1})
        self.assertAlmostEqual(scores[3], 1 * 2 + (-1) * (-2))     # = 4
        self.assertAlmostEqual(scores[4], (-1) * 2 + 1 * (-2))     # = -4

    def test_no_ratings_give_an_empty_matrix(self):
        self.assertTrue(similarity_from_ratings(ratings_frame([])).empty)


class RecommendationApiTests(BaseTest):
    """The same matrix, but stored in the database and asked for through the API."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.r1 = User.objects.create_user("r1", password="secret1234")
        self.r2 = User.objects.create_user("r2", password="secret1234")
        self.viewer = User.objects.create_user("viewer", password="secret1234")
        self.newbie = User.objects.create_user("newbie", password="secret1234")

        def make(title, author, status="done"):
            return Story.objects.create(author=author, title=title, content="<p>x</p>", status=status)

        self.s = {n: make(f"S{n}", self.anna) for n in range(1, 6)}
        self.hidden = make("Draft", self.anna, status="draft")    # rated like story 3, but not public
        self.mine = make("Mine", self.viewer)                       # rated like story 3, but the viewer's own

        # r1 / r2 ratings: the TINY matrix, plus the two extra stories rated like story 3
        for story, a, b in [(self.s[1], 5, 4), (self.s[2], 1, 2), (self.s[3], 5, 4),
                            (self.s[4], 1, 2), (self.hidden, 5, 4), (self.mine, 5, 4)]:
            Rating.objects.create(user=self.r1, story=story, value=a)
            Rating.objects.create(user=self.r2, story=story, value=b)

        # the viewer: average 3, likes story 1 (+2), dislikes story 2 (-2), story 5 is neutral
        for n, value in [(1, 5), (2, 1), (5, 3)]:
            Rating.objects.create(user=self.viewer, story=self.s[n], value=value)

    def ids(self, response):
        return [s["id"] for s in response.data["results"]]

    def test_personalised_list_follows_the_formula_and_the_exclusions(self):
        self.login_as(self.viewer)
        r = self.client.get("/api/recommendations/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["mode"], "personalised")
        # story 3 scores +4. Story 4 scores -4. Stories 1, 2, 5 are already rated,
        # "Mine" is the reader's own and "Draft" is not public, although both score +4.
        self.assertEqual(self.ids(r), [self.s[3].id])

    def test_cold_start_shows_top_rated_stories(self):
        self.login_as(self.newbie)
        r = self.client.get("/api/recommendations/")
        self.assertEqual(r.data["mode"], "top_rated")
        ids = self.ids(r)
        self.assertEqual(ids[0], self.s[1].id)           # best average: 5, 4, 5
        self.assertNotIn(self.s[5].id, ids)               # only one rating
        self.assertNotIn(self.hidden.id, ids)             # not public

    def test_two_ratings_is_still_cold_start(self):
        Rating.objects.create(user=self.newbie, story=self.s[1], value=5)
        Rating.objects.create(user=self.newbie, story=self.s[2], value=1)
        self.login_as(self.newbie)
        r = self.client.get("/api/recommendations/")
        self.assertEqual(r.data["mode"], "top_rated")
        self.assertEqual(r.data["ratings_given"], 2)

    def test_no_dummy_ratings_are_created(self):
        before = Rating.objects.count()
        self.login_as(self.newbie)
        self.client.get("/api/recommendations/")
        self.assertEqual(Rating.objects.count(), before)

    def test_cache_is_filled_and_cleared_when_a_rating_changes(self):
        self.login_as(self.viewer)
        self.client.get("/api/recommendations/")
        self.assertIsNotNone(cache.get(CACHE_KEY))                               # filled by the request
        self.client.put(f"/api/stories/{self.s[3].id}/rating/", {"value": 4})    # the viewer saves a rating
        self.assertIsNone(cache.get(CACHE_KEY))                                  # cleared by the signal

    def test_only_normal_users_can_ask(self):
        self.assertEqual(self.client.get("/api/recommendations/").status_code, 401)
        self.login_as(self.admin)
        self.assertEqual(self.client.get("/api/recommendations/").status_code, 403)


class SeedCommandTests(TestCase):
    def test_seed_creates_users_stories_and_ratings_once(self):
        args = dict(users=5, stories=10, ratings=30, stdout=io.StringIO(), stderr=io.StringIO())
        call_command("seed_demo", **args)
        self.assertEqual(User.objects.filter(username__startswith="demo_").count(), 5)
        self.assertEqual(Story.objects.filter(author__username__startswith="demo_").count(), 10)
        self.assertGreater(Rating.objects.count(), 0)
        call_command("seed_demo", **args)
        self.assertEqual(Story.objects.filter(author__username__startswith="demo_").count(), 10)

LONG_FIRST = """RULE long_first_story PRIORITY 10 ON story.publish
WHEN author.story_count == 0 AND story.words > 5
THEN HOLD_FOR_REVIEW"""
BANNED = """RULE too_short PRIORITY 20 ON story.publish WHEN story.words < 2 THEN HIDE"""


class ModerationTests(BaseTest):
    def setUp(self):
        super().setUp()
        PolicyRule.objects.create(name="long_first_story", text=LONG_FIRST)
        PolicyRule.objects.create(name="too_short", text=BANNED)

    def publish(self, content="<p>one two three</p><p>four five six</p>", **extra):
        self.login_as(self.ben)
        r = self.client.post("/api/stories/", {"title": "New", "content": content, **extra})
        self.assertEqual(r.status_code, 201, r.data)
        return Story.objects.get(pk=r.data["id"])

    def public_ids(self):
        self.client.force_authenticate(user=None)
        return [s["id"] for s in self.client.get("/api/stories/").data["results"]]

    def test_held_story_is_hidden_from_readers_and_logged(self):
        story = self.publish()
        self.assertTrue(story.in_review)
        self.assertNotIn(story.id, self.public_ids())
        self.assertEqual(self.client.get(f"/api/stories/{story.id}/").status_code, 404)
        decision = story.decisions.get()
        self.assertEqual((decision.winner, decision.facts["story.words"]), ("long_first_story", 6))

    def test_ordinary_story_is_published(self):
        story = self.publish("<p>short text</p>")
        self.assertIn(story.id, self.public_ids())
        self.assertFalse(PolicyDecision.objects.exists())

    def test_hide_rule_hides(self):
        self.assertFalse(self.publish("<p>one</p>").is_published)

    def test_draft_is_checked_when_it_is_published(self):
        story = self.publish(status="draft")
        self.assertFalse(story.in_review)
        self.login_as(self.ben)
        self.client.put(f"/api/stories/{story.id}/", {"title": "New", "content": story.content, "status": "done"})
        story.refresh_from_db()
        self.assertTrue(story.in_review)

    def test_editing_cannot_leave_review(self):
        story = self.publish()
        self.login_as(self.ben)
        self.client.put(f"/api/stories/{story.id}/", {"title": "New", "content": "<p>ok now</p>"})
        story.refresh_from_db()
        self.assertTrue(story.in_review)

    def test_edit_of_a_published_story_is_checked(self):
        story = self.publish("<p>short text</p>")
        self.login_as(self.ben)
        self.client.put(f"/api/stories/{story.id}/", {"title": "New", "content": "<p>a b c d e f g</p>"})
        story.refresh_from_db()
        self.assertTrue(story.in_review)

    def test_admin_approves_or_rejects(self):
        for decision, outcome, visible in (("approve", "approved", True), ("reject", "rejected", False)):
            story = self.publish()
            self.login_as(self.admin)
            r = self.client.post(f"/api/admin/stories/{story.id}/{decision}/", {"note": "Because."})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(story.decisions.get().outcome, outcome)
            self.assertEqual(story.id in self.public_ids(), visible)
            story.delete()

    def test_only_admin_can_approve(self):
        story = self.publish()
        self.login_as(self.ben)
        self.assertEqual(self.client.post(f"/api/admin/stories/{story.id}/approve/").status_code, 403)

    def test_broken_or_inactive_rule_does_not_block_publishing(self):
        PolicyRule.objects.filter(name="long_first_story").update(is_active=False)
        PolicyRule.objects.create(name="broken", text="RULE oops")
        with self.assertLogs("stories.moderation", "ERROR"):
            self.assertFalse(self.publish().in_review)

    def test_load_rules_command(self):
        PolicyRule.objects.all().delete()
        call_command("load_rules", stdout=io.StringIO())
        self.assertEqual(PolicyRule.objects.count(), 11)
        self.assertTrue(all(r.text.startswith(f"RULE {r.name} ") for r in PolicyRule.objects.all()))


class RulePageTests(BaseTest):
    def setUp(self):
        super().setUp()
        self.login_as(self.admin)

    def add(self, text=LONG_FIRST):
        return self.client.post("/api/admin/rules/", {"text": text}, format="json")

    def test_admin_writes_switches_and_deletes_a_rule(self):
        r = self.add()
        self.assertEqual((r.status_code, r.data["name"], r.data["is_active"]), (201, "long_first_story", True))
        url = f"/api/admin/rules/{r.data['id']}/"
        self.assertFalse(self.client.patch(url, {"is_active": False}, format="json").data["is_active"])
        changed = self.client.patch(url, {"text": LONG_FIRST.replace("> 5", "> 50")}, format="json")
        self.assertEqual((changed.status_code, changed.data["is_active"]), (200, False))
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_wrong_rules_are_not_saved(self):
        wrong = "\n\n" + LONG_FIRST.replace("story.words", "story.wrods")
        self.assertIn("line 4", str(self.add(wrong).data["text"]))
        self.assertEqual(self.add(LONG_FIRST + "\n" + BANNED).status_code, 400)
        self.assertEqual(PolicyRule.objects.exclude(name="copied_story").count(), 0)
        self.add()
        self.assertIn("already a rule", str(self.add().data["text"]))

    def test_check_does_not_save(self):
        r = self.client.post("/api/admin/rules/check/", {"text": BANNED}, format="json")
        self.assertEqual((r.status_code, r.data["name"]), (200, "too_short"))
        self.assertEqual(PolicyRule.objects.exclude(name="copied_story").count(), 0)

    def test_words_and_log(self):
        self.assertIn("story.words", self.client.get("/api/admin/rules/words/").data["facts"])
        PolicyDecision.objects.create(story=self.story, actions=["HIDE"], winner="too_short",
                                      matched=["too_short"], facts={"story.words": 1})
        entry = self.client.get("/api/admin/decisions/").data["results"][0]
        self.assertEqual((entry["story_title"], entry["reviewed_by"]), ("Anna story", None))

    def test_normal_users_are_refused(self):
        self.login_as(self.ben)
        for url in ("/api/admin/rules/", "/api/admin/rules/words/", "/api/admin/decisions/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.add().status_code, 403)


class ReviewProcessTests(BaseTest):
    def setUp(self):
        super().setUp()
        PolicyRule.objects.create(name="long_first_story", text=LONG_FIRST)
        self.login_as(self.ben)
        r = self.client.post("/api/stories/", {"title": "New", "content": "<p>one two three four five six</p>"})
        self.held = Story.objects.get(pk=r.data["id"])

    def act(self, user, url, **data):
        self.login_as(user)
        r = self.client.post(url, data)
        self.held.refresh_from_db()
        return r

    def admin_does(self, action, **data):
        return self.act(self.admin, f"/api/admin/stories/{self.held.id}/{action}/", **data)

    def resubmit(self, user, **data):
        return self.act(user, f"/api/stories/{self.held.id}/resubmit/", **data)

    def test_reject_needs_a_reason(self):
        self.assertEqual(self.admin_does("reject", note="  ").status_code, 400)
        self.assertEqual(self.held.state, "in_review")

    def test_reject_resubmit_approve_and_history(self):
        self.admin_does("reject", note="Too rough.")
        self.assertEqual(self.held.state, "rejected")
        self.login_as(self.ben)
        self.assertEqual(self.client.get(f"/api/stories/{self.held.id}/").data["moderation_note"], "Too rough.")

        self.assertEqual(self.resubmit(self.ben, note="Fixed.").status_code, 200)
        self.login_as(self.admin)
        entry = self.client.get("/api/admin/reviews/").data[0]
        self.assertEqual((entry["moderation_note"], entry["held_by"]["rule"]), ("Fixed.", "long_first_story"))

        self.admin_does("approve")
        self.assertEqual(self.held.state, "public")
        self.assertEqual([(e.action, e.to_state) for e in self.held.events.all()],
                         [("hold", "in_review"), ("reject", "rejected"),
                          ("resubmit", "in_review"), ("approve", "public")])

    def test_only_the_author_resubmits_and_only_after_rejection(self):
        self.assertEqual(self.resubmit(self.ben).status_code, 400)
        self.admin_does("reject", note="No.")
        self.assertEqual(self.resubmit(self.anna).status_code, 404)

    def test_impossible_moves_are_refused(self):
        self.admin_does("approve")
        self.assertEqual(self.admin_does("approve").status_code, 400)
        self.assertEqual(self.admin_does("reject", note="x").status_code, 400)

    def test_admin_unpublish_and_publish_are_in_the_history(self):
        self.login_as(self.admin)
        for published in (False, True):
            self.client.patch(f"/api/admin/stories/{self.held.id}/", {"is_published": published})
        self.assertEqual([e.action for e in self.held.events.all()], ["hold", "hide", "restore"])

    def test_queue_is_for_admins(self):
        self.login_as(self.ben)
        self.assertEqual(self.client.get("/api/admin/reviews/").status_code, 403)


@override_settings(AI_PROVIDER="fake", GROQ_API_KEY="")
class AiCheckTests(BaseTest):
    TOXIC = "WHEN ai.toxicity >= 0.85 THEN HOLD_FOR_REVIEW"

    def rule(self, text, name="toxic"):
        PolicyRule.objects.create(name=name, text=f"RULE {name} PRIORITY 1 ON story.publish {text}")

    def publish(self, content, status="done"):
        self.login_as(self.anna)
        r = self.client.post("/api/stories/", {"title": "New", "content": content, "status": status})
        self.assertEqual(r.status_code, 201, r.data)
        return Story.objects.get(pk=r.data["id"])

    def test_a_toxic_story_is_held_and_the_score_is_logged(self):
        self.rule(self.TOXIC)
        story = self.publish("<p>You are an idiot</p>")
        self.assertTrue(story.in_review)
        self.assertEqual(story.decisions.get().facts["ai.toxicity"], 0.95)

    def test_admins_are_told_when_the_ai_flagged_a_story(self):
        self.rule(self.TOXIC)
        self.publish("<p>You are an idiot</p>")
        self.login_as(self.admin)
        self.assertTrue(self.client.get("/api/admin/reviews/").data[0]["held_by"]["by_ai"])
        self.assertTrue(self.client.get("/api/admin/decisions/").data["results"][0]["by_ai"])

    def test_a_kind_story_is_published(self):
        self.rule(self.TOXIC)
        self.assertFalse(self.publish("<p>A calm day</p>").in_review)

    def test_an_edit_is_checked_again(self):
        self.rule(self.TOXIC)
        story = self.publish("<p>A calm day</p>")
        r = self.client.put(f"/api/stories/{story.pk}/",
                            {"title": "New", "content": "<p>Stupid reader</p>", "status": "done"})
        self.assertEqual(r.status_code, 200, r.data)
        story.refresh_from_db()
        self.assertTrue(story.in_review)

    def test_drafts_are_not_sent(self):
        self.rule(self.TOXIC)
        self.publish("<p>You are an idiot</p>", status="draft")
        self.assertFalse(AiScore.objects.exists())

    def test_nothing_is_sent_when_no_rule_asks(self):
        Setting.objects.create(key="ai.suggest_genres", value=0)
        self.rule("WHEN story.words < 1 THEN HIDE")
        self.publish("<p>You are an idiot</p>")
        self.assertFalse(AiScore.objects.exists())

    @override_settings(AI_PROVIDER="")
    def test_without_a_key_publishing_works_as_before(self):
        self.rule(self.TOXIC)
        self.assertFalse(self.publish("<p>You are an idiot</p>").in_review)

    def test_an_outage_never_blocks_publishing_but_a_rule_can_react(self):
        self.rule(self.TOXIC)
        with patch("ai.FakeProvider.rate", side_effect=ai.ProviderError("down")):
            self.assertFalse(self.publish("<p>You are an idiot</p>").in_review)
            self.rule('WHEN ai.status == "unavailable" THEN HOLD_FOR_REVIEW', name="ai_down")
            self.assertTrue(self.publish("<p>Another</p>").in_review)


@override_settings(AI_PROVIDER="fake", GROQ_API_KEY="")
class CommentTests(BaseTest):
    def rule(self, text, event="comment.create", name="c"):
        PolicyRule.objects.create(name=name, text=f"RULE {name} PRIORITY 1 ON {event} {text}")

    def comment(self, text="Nice story", user=None):
        self.login_as(user or self.ben)
        r = self.client.post(f"/api/stories/{self.story.pk}/comments/", {"text": text})
        self.assertEqual(r.status_code, 201, r.data)
        return Comment.objects.get(pk=r.data["id"])

    def listed(self, user=None):
        self.client.force_authenticate(user=user)
        return [c["text"] for c in self.client.get(f"/api/stories/{self.story.pk}/comments/").data["results"]]

    def report(self, comment, user):
        self.login_as(user)
        return self.client.post(f"/api/comments/{comment.pk}/report/")

    def test_everyone_reads_and_only_users_write(self):
        self.comment()
        self.assertEqual(self.listed(), ["Nice story"])
        self.client.force_authenticate(user=None)
        url = f"/api/stories/{self.story.pk}/comments/"
        self.assertEqual(self.client.post(url, {"text": "x"}).status_code, 401)
        self.login_as(self.admin)
        self.assertEqual(self.client.post(url, {"text": "x"}).status_code, 403)

    def test_empty_and_very_long_comments_are_refused(self):
        self.login_as(self.ben)
        for text in ("   ", "x" * 2001):
            r = self.client.post(f"/api/stories/{self.story.pk}/comments/", {"text": text})
            self.assertEqual(r.status_code, 400)

    def test_no_comments_on_a_draft(self):
        Story.objects.filter(pk=self.story.pk).update(status="draft")
        self.login_as(self.ben)
        r = self.client.post(f"/api/stories/{self.story.pk}/comments/", {"text": "x"})
        self.assertEqual(r.status_code, 404)

    def test_who_can_edit_and_delete(self):
        comment = self.comment()
        url = f"/api/comments/{comment.pk}/"
        self.login_as(self.anna)
        self.assertEqual(self.client.put(url, {"text": "changed"}).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.login_as(self.ben)
        self.assertEqual(self.client.put(url, {"text": "changed"}).data["text"], "changed")
        self.login_as(self.admin)
        self.assertEqual(self.client.put(url, {"text": "no"}).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.assertEqual(self.client.delete(f"/api/admin/comments/{comment.pk}/").status_code, 204)

    def test_a_toxic_comment_is_held_and_only_its_writer_sees_it(self):
        self.rule("WHEN ai.toxicity >= 0.85 THEN HOLD_FOR_REVIEW")
        comment = self.comment("You idiot")
        self.assertEqual(comment.state, "in_review")
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.listed(self.anna), [])
        self.assertEqual(self.listed(self.ben), ["You idiot"])
        self.assertEqual(comment.decisions.get().facts["ai.toxicity"], 0.95)

    def test_an_edit_is_checked_again(self):
        self.rule("WHEN ai.toxicity >= 0.85 THEN HIDE")
        comment = self.comment()
        self.client.put(f"/api/comments/{comment.pk}/", {"text": "stupid"})
        comment.refresh_from_db()
        self.assertEqual(comment.state, "hidden")

    def test_review_of_a_comment(self):
        self.rule("WHEN comment.words < 3 THEN HOLD_FOR_REVIEW")
        comment = self.comment("Short one")
        self.login_as(self.admin)
        queue = self.client.get("/api/admin/comments/reviews/").data
        self.assertEqual(queue[0]["held_by"]["rule"], "c")
        url = f"/api/admin/comments/{comment.pk}/"
        self.assertEqual(self.client.post(url + "reject/").status_code, 400)
        self.assertEqual(self.client.post(url + "reject/", {"note": "too short"}).status_code, 200)
        self.assertEqual(comment.decisions.get().outcome, "rejected")
        self.login_as(self.ben)
        mine = self.client.get(f"/api/stories/{self.story.pk}/comments/").data["results"][0]
        self.assertEqual(mine["note"], "too short")
        r = self.client.put(f"/api/comments/{comment.pk}/", {"text": "again"})
        self.assertEqual(r.status_code, 400)

    def test_three_reports_hold_a_comment_and_approval_resets_the_count(self):
        self.rule("WHEN reports.count >= 3 THEN HOLD_FOR_REVIEW", event="report.create")
        comment = self.comment()
        readers = [User.objects.create_user(f"r{i}", password="secret1234") for i in range(4)]
        for reader in (readers[0], readers[0], readers[1]):  # a second report does not count
            self.assertEqual(self.report(comment, reader).status_code, 204)
        comment.refresh_from_db()
        self.assertEqual(comment.state, "public")
        self.report(comment, readers[2])
        comment.refresh_from_db()
        self.assertEqual(comment.state, "in_review")
        self.login_as(self.admin)
        self.client.post(f"/api/admin/comments/{comment.pk}/approve/")
        self.report(comment, readers[3])
        comment.refresh_from_db()
        self.assertEqual(comment.state, "public")

    def test_you_cannot_report_yourself(self):
        self.assertEqual(self.report(self.comment(), self.ben).status_code, 400)

    def test_comment_decisions_are_not_shown_as_story_decisions(self):
        self.rule("WHEN comment.words < 3 THEN HOLD_FOR_REVIEW")
        self.comment("Short")
        Story.objects.filter(pk=self.story.pk).update(in_review=True)
        self.login_as(self.admin)
        self.assertIsNone(self.client.get("/api/admin/reviews/").data[0]["held_by"])
        self.assertEqual(self.client.get("/api/admin/decisions/").data["results"][0]["comment_text"], "Short")

    def test_thumbs_up_and_down_are_counted_once_for_each_reader(self):
        comment = self.comment()
        url = f"/api/comments/{comment.pk}/vote/"
        self.login_as(self.anna)
        self.client.put(url, {"value": 1})
        r = self.client.put(url, {"value": 1})
        self.assertEqual((r.data["likes"], r.data["dislikes"], r.data["my_vote"]), (1, 0, 1))
        r = self.client.put(url, {"value": -1})  # changing the vote moves it
        self.assertEqual((r.data["likes"], r.data["dislikes"], r.data["my_vote"]), (0, 1, -1))
        self.client.force_authenticate(user=None)
        listed = self.client.get(f"/api/stories/{self.story.pk}/comments/").data["results"][0]
        self.assertEqual((listed["dislikes"], listed["my_vote"]), (1, None))
        self.assertEqual(self.client.put(url, {"value": 1}).status_code, 401)
        self.login_as(self.anna)
        self.assertEqual(self.client.delete(url).data["dislikes"], 0)

    def test_votes_that_are_refused(self):
        comment = self.comment()
        url = f"/api/comments/{comment.pk}/vote/"
        self.assertEqual(self.client.put(url, {"value": 1}).status_code, 400)  # own comment
        self.login_as(self.anna)
        self.assertEqual(self.client.put(url, {"value": 5}).status_code, 400)
        Comment.objects.filter(pk=comment.pk).update(state="hidden")
        self.assertEqual(self.client.put(url, {"value": 1}).status_code, 404)


class FollowTests(BaseTest):
    def follow(self, user=None):
        self.login_as(user or self.ben)
        return self.client.put("/api/authors/anna/follow/")

    def publish(self, content="<p>Hello</p>", status="done"):
        self.login_as(self.anna)
        r = self.client.post("/api/stories/", {"title": "New", "content": content, "status": status})
        self.assertEqual(r.status_code, 201, r.data)
        return Story.objects.get(pk=r.data["id"])

    def told(self, user):
        self.login_as(user)
        return [n["text"] for n in self.client.get("/api/notifications/").data["results"]]

    def rule(self, condition, action):
        PolicyRule.objects.create(name="f", text=f"RULE f PRIORITY 1 ON story.publish WHEN {condition} THEN {action}")

    def test_follow_and_stop(self):
        self.assertEqual(self.follow().data, {"following": True, "followers": 1})
        self.assertEqual(self.follow().data["followers"], 1)  # twice is still once
        self.assertTrue(self.client.get("/api/authors/anna/").data["following"])
        r = self.client.delete("/api/authors/anna/follow/")
        self.assertEqual(r.data, {"following": False, "followers": 0})

    def test_who_cannot_follow(self):
        self.assertEqual(self.follow(self.anna).status_code, 400)
        self.assertEqual(self.follow(self.admin).status_code, 403)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.put("/api/authors/anna/follow/").status_code, 401)

    def test_following_shows_the_authors_and_only_public_stories(self):
        Story.objects.create(author=self.anna, title="Secret", content="x", status="draft")
        self.follow()
        anna = self.client.get("/api/following/").data["results"][0]
        self.assertEqual((anna["username"], anna["followers"]), ("anna", 1))
        self.assertEqual([story["title"] for story in anna["stories"]], ["Anna story"])
        self.client.delete("/api/authors/anna/follow/")
        self.assertEqual(self.client.get("/api/following/").data["results"], [])

    def test_a_profile_is_shown_on_the_author_page(self):
        self.login_as(self.anna)
        r = self.client.put("/api/profile/", {"nickname": "Annie", "bio": "I write."})
        self.assertEqual(r.status_code, 200, r.data)
        self.client.force_authenticate(user=None)
        data = self.client.get("/api/authors/anna/").data
        self.assertEqual((data["nickname"], data["bio"], data["avatar"]), ("Annie", "I write.", None))
        self.assertEqual(self.client.put("/api/profile/", {"bio": "x"}).status_code, 401)
        self.login_as(self.anna)
        self.assertEqual(self.client.put("/api/profile/", {"bio": "x" * 301}).status_code, 400)

    def test_avatar_upload_and_removal(self):
        picture = io.BytesIO()
        Image.new("RGB", (8, 8)).save(picture, "PNG")
        self.login_as(self.anna)
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            upload = SimpleUploadedFile("me.png", picture.getvalue(), content_type="image/png")
            r = self.client.put("/api/profile/", {"avatar": upload}, format="multipart")
            self.assertIn("/media/avatars/", r.data["avatar"])
            r = self.client.put("/api/profile/", {"avatar": ""}, format="multipart")
            self.assertIsNone(r.data["avatar"])
            fake = SimpleUploadedFile("me.png", b"not a picture", content_type="image/png")
            r = self.client.put("/api/profile/", {"avatar": fake}, format="multipart")
            self.assertEqual(r.status_code, 400)

    def test_followers_are_told_once(self):
        self.follow()
        story = self.publish()
        self.client.put(f"/api/stories/{story.pk}/", {"title": "New 2", "content": "<p>Hi</p>", "status": "done"})
        self.assertEqual(self.told(self.ben), ['anna published "New"'])

    def test_a_draft_is_announced_when_it_is_published(self):
        self.follow()
        story = self.publish(status="draft")
        self.assertEqual(self.told(self.ben), [])
        self.login_as(self.anna)
        self.client.put(f"/api/stories/{story.pk}/", {"title": "New", "content": "<p>Hi</p>", "status": "done"})
        self.assertEqual(self.told(self.ben), ['anna published "New"'])

    def test_a_held_story_is_announced_only_after_approval(self):
        self.rule("story.words < 5", "HOLD_FOR_REVIEW")
        self.follow()
        story = self.publish()
        self.assertEqual(self.told(self.ben), [])
        self.assertEqual(self.told(self.anna), ['Your story "New" is waiting for review'])
        self.login_as(self.admin)
        self.client.post(f"/api/admin/stories/{story.pk}/approve/")
        self.assertEqual(self.told(self.ben), ['anna published "New"'])
        self.assertIn('Your story "New" was approved', self.told(self.anna))

    def test_a_rejection_carries_the_reason_and_can_be_marked_read(self):
        self.rule("story.words < 5", "HOLD_FOR_REVIEW")
        story = self.publish()
        self.login_as(self.admin)
        self.client.post(f"/api/admin/stories/{story.pk}/reject/", {"note": "too short"})
        self.assertIn('Your story "New" was rejected: too short', self.told(self.anna))
        self.assertEqual(self.client.get("/api/notifications/").data["unread"], 2)
        self.assertEqual(self.client.post("/api/notifications/").status_code, 204)
        self.assertEqual(self.client.get("/api/notifications/").data["unread"], 0)
        self.assertEqual(Notification.objects.filter(user=self.ben).count(), 0)


class RoleTests(BaseTest):
    def role(self, name):
        return Role.objects.get(name=name)

    def give(self, user, name, by=None):
        self.login_as(by or self.admin)
        return self.client.put(f"/api/admin/users/{user.pk}/role/", {"role": self.role(name).pk})

    def moderator(self):
        person = User.objects.create_user("mia", password="secret1234")
        self.assertEqual(self.give(person, "moderator").status_code, 200)
        person.refresh_from_db()
        return person

    def test_a_moderator_reviews_but_cannot_change_rules_users_or_roles(self):
        mia = self.moderator()
        self.assertTrue(mia.is_staff)
        self.login_as(mia)
        self.assertEqual(self.client.get("/api/admin/reviews/").status_code, 200)
        self.assertEqual(self.client.get("/api/admin/decisions/").status_code, 200)
        for url in ("/api/admin/rules/", "/api/admin/users/", "/api/admin/roles/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_a_reader_cannot_write_stories_but_can_comment(self):
        self.assertEqual(self.give(self.ben, "reader").status_code, 200)
        self.login_as(self.ben)
        story = {"title": "t", "content": "<p>x</p>"}
        self.assertEqual(self.client.post("/api/stories/", story).status_code, 403)
        r = self.client.post(f"/api/stories/{self.story.pk}/comments/", {"text": "hi"})
        self.assertEqual(r.status_code, 201)

    def test_changing_a_role_changes_what_its_people_can_do(self):
        author = self.role("author")
        self.login_as(self.admin)
        keep = [p for p in author.permissions if p != "story.rate"]
        r = self.client.put(f"/api/admin/roles/{author.pk}/",
                            {"name": "author", "permissions": keep}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.login_as(self.ben)
        r = self.client.put(f"/api/stories/{self.story.pk}/rating/", {"value": 5})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("story.rate", self.client.get("/api/me/").data["permissions"])

    def test_nobody_can_give_more_than_they_have(self):
        self.login_as(self.admin)
        r = self.client.post("/api/admin/roles/", {"name": "helper", "staff": True,
                             "permissions": ["role.manage", "review.decide"]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        helper = User.objects.create_user("hal", password="secret1234")
        self.give(helper, "helper")
        helper.refresh_from_db()
        other = User.objects.create_user("oz", password="secret1234")
        self.assertEqual(self.give(other, "admin", by=helper).status_code, 400)
        self.assertEqual(self.give(self.admin, "moderator", by=helper).status_code, 400)
        r = self.client.post("/api/admin/roles/", {"name": "boss", "staff": True,
                             "permissions": ["policy.edit"]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_protected_roles_and_accounts(self):
        self.login_as(self.admin)
        admin_role, author = self.role("admin"), self.role("author")
        r = self.client.put(f"/api/admin/roles/{admin_role.pk}/", {"name": "admin", "permissions": []},
                            format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.delete(f"/api/admin/roles/{author.pk}/").status_code, 400)
        self.assertEqual(self.give(self.admin, "moderator").status_code, 400)  # yourself
        self.assertEqual(self.give(self.root, "moderator").status_code, 400)
        self.assertEqual(self.give(self.anna, "moderator").status_code, 400)  # has a story

    def test_a_role_in_use_cannot_be_deleted(self):
        self.login_as(self.admin)
        r = self.client.post("/api/admin/roles/", {"name": "guest"}, format="json")
        self.give(self.ben, "guest")
        self.assertEqual(self.client.delete(f"/api/admin/roles/{r.data['id']}/").status_code, 400)
        self.give(self.ben, "author")
        self.assertEqual(self.client.delete(f"/api/admin/roles/{r.data['id']}/").status_code, 204)

    def test_a_person_without_stories_can_be_given_back(self):
        mia = self.moderator()
        self.assertEqual(self.give(mia, "author").status_code, 200)
        mia.refresh_from_db()
        self.assertFalse(mia.is_staff)


class SettingsTests(BaseTest):
    URL = "/api/admin/settings/"

    def test_only_allowed_people_change_settings(self):
        self.login_as(self.ben)
        self.assertEqual(self.client.put(self.URL, {"recommend.count": 5}).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/settings/").data["recommend.count"], 10)

    def test_a_change_is_checked_saved_and_logged(self):
        self.login_as(self.admin)
        r = self.client.put(self.URL, {"recommend.count": 5, "upload.max_image_mb": 99}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get("/api/settings/").data["recommend.count"], 10)  # nothing saved
        self.assertEqual(self.client.put(self.URL, {"nonsense": 1}).status_code, 400)
        self.assertEqual(self.client.put(self.URL, {"recommend.count": "5"}).status_code, 200)
        self.assertEqual(self.client.get("/api/settings/").data["recommend.count"], 5)
        log = self.client.get(self.URL + "log/").data["results"]
        self.assertEqual([(c["old"], c["new"]) for c in log], [("10", "5")])

    def test_the_comment_limit_follows_the_setting(self):
        self.login_as(self.admin)
        self.client.put(self.URL, {"comment.max_length": 100})
        self.login_as(self.ben)
        url = f"/api/stories/{self.story.pk}/comments/"
        self.assertEqual(self.client.post(url, {"text": "a" * 101}).status_code, 400)
        self.assertEqual(self.client.post(url, {"text": "a" * 100}).status_code, 201)

    def test_genres_can_be_added_renamed_and_deleted(self):
        self.login_as(self.admin)
        r = self.client.post("/api/admin/genres/", {"name": "Space  Opera"})
        self.assertEqual((r.status_code, r.data["name"], r.data["slug"]), (201, "Space Opera", "space-opera"))
        url = f"/api/admin/genres/{r.data['id']}/"
        self.assertEqual(self.client.post("/api/admin/genres/", {"name": "space opera"}).status_code, 400)
        self.assertEqual(self.client.patch(url, {"name": "Space"}).status_code, 200)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(len(self.client.get("/api/admin/settings/log/").data["results"]), 3)

    def test_a_genre_in_use_is_protected(self):
        genre = Genre.objects.create(name="Western", slug="western")
        self.story.genres.add(genre)
        self.login_as(self.admin)
        url = f"/api/admin/genres/{genre.pk}/"
        self.assertEqual(self.client.delete(url).status_code, 400)
        PolicyRule.objects.create(name="w", text='RULE w PRIORITY 1 ON story.publish WHEN story.genres CONTAINS "Western" THEN HIDE')
        r = self.client.patch(url, {"name": "Cowboys"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("w", r.data["detail"])


class DryRunAndVersionTests(BaseTest):
    URL = "/api/admin/rules/test/"

    def rule(self, condition, action="HIDE", name="t", priority=5, event="story.publish"):
        return f"RULE {name} PRIORITY {priority} ON {event}\nWHEN {condition}\nTHEN {action}"

    def setUp(self):
        super().setUp()
        PolicyRule.objects.all().delete()
        self.login_as(self.admin)

    def test_it_shows_matches_and_changes_nothing(self):
        r = self.client.post(self.URL, {"text": self.rule("story.words >= 0")})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["matched"], r.data["checked"])
        self.assertGreater(r.data["matched"], 0)
        self.story.refresh_from_db()
        self.assertEqual(self.story.state, "public")
        self.assertFalse(PolicyDecision.objects.exists())
        self.assertFalse(PolicyRule.objects.exists())

    def test_it_says_when_a_stronger_rule_would_decide(self):
        PolicyRule.objects.create(name="strong", text=self.rule("story.words >= 0", name="strong", priority=9))
        r = self.client.post(self.URL, {"text": self.rule("story.words >= 0", "HOLD_FOR_REVIEW")})
        self.assertEqual(r.data["overruled"], r.data["matched"])
        self.assertEqual(r.data["matches"][0]["decided_by"], "strong")

    def test_comments_can_be_tried_and_mistakes_are_refused(self):
        Comment.objects.create(story=self.story, author=self.ben, text="one two three")
        r = self.client.post(self.URL, {"text": self.rule("comment.words > 2", event="comment.create")})
        self.assertEqual((r.data["checked"], r.data["matched"]), (1, 1))
        self.assertEqual(self.client.post(self.URL, {"text": "nonsense"}).status_code, 400)
        self.login_as(self.ben)
        self.assertEqual(self.client.post(self.URL, {"text": "x"}).status_code, 403)

    def test_the_ai_is_not_called(self):
        with self.settings(AI_PROVIDER="fake"), patch("ai.FakeProvider.rate") as rate:
            r = self.client.post(self.URL, {"text": self.rule("ai.toxicity > 0.5")})
        rate.assert_not_called()
        self.assertEqual(r.data["not_rated"], r.data["checked"])

    def test_every_change_keeps_a_version(self):
        first = self.rule("story.words < 1")
        r = self.client.post("/api/admin/rules/", {"text": first})
        url = f"/api/admin/rules/{r.data['id']}/"
        second = self.rule("story.words < 2")
        self.client.patch(url, {"text": second})
        self.client.patch(url, {"is_active": False})  # no new text, no new version
        versions = self.client.get(url + "versions/").data
        self.assertEqual([(v["number"], v["text"]) for v in versions], [(2, second), (1, first)])

    def test_a_rule_from_before_keeps_its_old_text(self):
        old = self.rule("story.words < 1")
        rule = PolicyRule.objects.create(name="t", text=old)
        self.client.patch(f"/api/admin/rules/{rule.pk}/", {"text": self.rule("story.words < 2")})
        self.assertEqual(RuleVersion.objects.get(rule=rule, number=1).text, old)


@override_settings(AI_PROVIDER="fake", GROQ_API_KEY="")
class BackgroundCheckTests(BaseTest):
    TOXIC = "RULE toxic PRIORITY 1 ON story.publish WHEN ai.toxicity >= 0.85 THEN HOLD_FOR_REVIEW"

    def publish(self, content, run=True):
        """run=False: the job is queued but not done yet, as with the background thread."""
        self.login_as(self.anna)
        data = {"title": "New", "content": content, "status": "done"}
        if run:
            r = self.client.post("/api/stories/", data)
        else:
            with patch("stories.jobs.start"):
                r = self.client.post("/api/stories/", data)
        self.assertEqual(r.status_code, 201, r.data)
        return Story.objects.get(pk=r.data["id"])

    def test_a_story_waiting_for_the_ai_is_hidden_from_readers(self):
        PolicyRule.objects.create(name="toxic", text=self.TOXIC)
        story = self.publish("<p>A calm day</p>", run=False)
        self.assertTrue(story.checking)
        self.assertFalse(Story.objects.public().filter(pk=story.pk).exists())
        self.login_as(self.ben)
        self.assertEqual(self.client.get(f"/api/stories/{story.pk}/").status_code, 404)
        jobs.run_pending()
        story.refresh_from_db()
        self.assertFalse(story.checking)
        self.assertEqual(self.client.get(f"/api/stories/{story.pk}/").status_code, 200)

    def test_without_an_ai_rule_nobody_waits(self):
        story = self.publish("<p>A calm day</p>", run=False)
        self.assertFalse(story.checking)

    def test_a_change_during_the_check_is_checked_again(self):
        PolicyRule.objects.create(name="toxic", text=self.TOXIC)
        story = self.publish("<p>A calm day</p>", run=False)
        real = jobs.moderation.analyse

        def change_then_analyse(*args, **kwargs):
            Story.objects.filter(pk=story.pk).update(content="<p>You idiot</p>")
            jobs.moderation.analyse = real
            return real(*args, **kwargs)

        with patch.object(jobs.moderation, "analyse", change_then_analyse):
            jobs.run_pending()
        story.refresh_from_db()
        self.assertTrue(story.in_review)
        self.assertEqual(AiJob.objects.filter(status="done").count(), 2)

    def test_a_job_that_keeps_crashing_does_not_keep_the_story_hidden(self):
        PolicyRule.objects.create(name="toxic", text=self.TOXIC)
        story = self.publish("<p>A calm day</p>", run=False)
        with patch("stories.moderation.analyse", side_effect=RuntimeError("bug")), self.assertLogs("stories.jobs"):
            jobs.run_pending()
        story.refresh_from_db()
        self.assertEqual((AiJob.objects.get().status, AiJob.objects.get().tries), ("failed", 3))
        self.assertFalse(story.checking)

    def test_spam_is_held(self):
        PolicyRule.objects.create(name="spam", text=self.TOXIC.replace("toxic", "spam", 1).replace("ai.toxicity", "ai.spam"))
        self.assertTrue(self.publish("<p>Click here for free money</p>").in_review)

    def test_genres_are_suggested_and_the_author_decides(self):
        Genre.objects.get_or_create(name="Horror", defaults={"slug": "horror"})
        Genre.objects.get_or_create(name="Fantasy", defaults={"slug": "fantasy"})
        story = self.publish("<p>A horror and fantasy night</p>")
        self.assertEqual(sorted(story.suggested_genres), ["Fantasy", "Horror"])
        url = f"/api/stories/{story.pk}/suggestions/"
        self.login_as(self.ben)
        self.assertEqual(self.client.post(url, {"genre": "Horror", "accept": True}).status_code, 404)
        self.assertEqual(self.client.get(f"/api/stories/{story.pk}/").data["suggested_genres"], [])
        self.login_as(self.anna)
        self.client.post(url, {"genre": "Horror", "accept": True})
        r = self.client.post(url, {"genre": "Fantasy", "accept": False})
        self.assertEqual((r.data["genre_names"], r.data["suggested_genres"]), (["Horror"], []))

    def test_a_comment_waits_for_the_ai_too(self):
        PolicyRule.objects.create(name="c", text="RULE c PRIORITY 1 ON comment.create WHEN ai.toxicity >= 0.85 THEN HOLD_FOR_REVIEW")
        self.login_as(self.ben)
        url = f"/api/stories/{self.story.pk}/comments/"
        with patch("stories.jobs.start"):
            r = self.client.post(url, {"text": "You idiot"})
        self.assertEqual(r.data["state"], "checking")
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(url).data["results"], [])
        jobs.run_pending()
        self.assertEqual(Comment.objects.get().state, "in_review")


class ReplyTests(BaseTest):
    def setUp(self):
        super().setUp()
        self.url = f"/api/stories/{self.story.pk}/comments/"
        self.first = Comment.objects.create(story=self.story, author=self.ben, text="first")

    def post(self, user, text, reply_to):
        self.login_as(user)
        return self.client.post(self.url, {"text": text, "reply_to": reply_to})

    def told(self, user):
        return [n.text for n in Notification.objects.filter(user=user) if "replied" in n.text]

    def test_a_reply_goes_under_the_comment_and_its_writer_is_told(self):
        r = self.post(self.anna, "thanks", self.first.pk)
        self.assertEqual((r.status_code, r.data["parent"], r.data["reply_to_username"]),
                         (201, self.first.pk, self.ben.username))
        self.assertEqual(len(self.told(self.ben)), 1)
        # A reply to a reply stays one level deep, and tells the person who was answered.
        r2 = self.post(self.ben, "welcome", r.data["id"])
        self.assertEqual((r2.data["parent"], r2.data["reply_to_username"]), (self.first.pk, self.anna.username))
        self.assertEqual(len(self.told(self.anna)), 1)

    def test_nobody_is_told_about_their_own_reply(self):
        self.post(self.ben, "and more", self.first.pk)
        self.assertEqual(self.told(self.ben), [])

    def test_only_public_comments_of_this_story_can_be_answered(self):
        other = Story.objects.create(author=self.anna, title="o", content="<p>x</p>")
        elsewhere = Comment.objects.create(story=other, author=self.ben, text="e")
        held = Comment.objects.create(story=self.story, author=self.ben, text="h", state="in_review")
        for target in (elsewhere.pk, held.pk, 999999, "abc"):
            self.assertEqual(self.post(self.anna, "x", target).status_code, 400, target)

    def test_a_held_reply_tells_nobody_until_it_is_approved(self):
        PolicyRule.objects.create(name="c", text="RULE c PRIORITY 1 ON comment.create WHEN comment.words > 3 THEN HOLD_FOR_REVIEW")
        r = self.post(self.anna, "one two three four", self.first.pk)
        self.assertEqual((r.data["state"], self.told(self.ben)), ("in_review", []))
        self.login_as(self.admin)
        self.client.post(f"/api/admin/comments/{r.data['id']}/approve/")
        self.assertEqual(len(self.told(self.ben)), 1)

    def test_replies_disappear_with_the_comment_above(self):
        self.post(self.anna, "thanks", self.first.pk)
        Comment.objects.filter(pk=self.first.pk).update(state="hidden")
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).data["results"], [])
        self.login_as(self.ben)
        self.client.delete(f"/api/comments/{self.first.pk}/")
        self.assertFalse(Comment.objects.exists())


class TextSimilarityTests(unittest.TestCase):
    def test_shared_words_make_stories_alike_and_common_words_do_not(self):
        vectors = textsim.vectors({
            1: textsim.words_of("the dragon and the castle"),
            2: textsim.words_of("the dragon flew to the castle and back"),
            3: textsim.words_of("the office and the printer"),
            4: textsim.words_of("the kitchen and the soup"),
        })
        self.assertGreater(textsim.similarity(vectors[1], vectors[2]), 0.3)
        self.assertEqual(textsim.similarity(vectors[1], vectors[3]), 0)

    def test_with_many_stories_a_word_in_most_of_them_is_ignored(self):
        documents = {i: ["often", f"own{i}"] for i in range(textsim.MANY_STORIES)}
        documents[0] = ["rare"]
        self.assertNotIn("often", textsim.vectors(documents)[1])

    def test_a_small_library_still_finds_matches(self):
        vectors = textsim.vectors({1: ["dragon"], 2: ["dragon"], 3: ["dragon"], 4: ["office"], 5: ["soup"]})
        self.assertGreater(textsim.similarity(vectors[1], vectors[2]), 0.9)

    def test_the_more_ratings_the_more_they_count(self):
        ratings = pd.Series({1: 1.0, 2: 0.0})
        text = pd.Series({1: 0.0, 2: 1.0})
        new = recommender.blend(ratings, text, {1: 0, 2: 0}, half=5)
        self.assertGreater(new[2], new[1])
        old = recommender.blend(ratings, text, {1: 50, 2: 50}, half=5)
        self.assertGreater(old[1], old[2])


class ColdStartTests(BaseTest):
    def test_a_new_story_without_ratings_is_recommended_for_its_words(self):
        reader = User.objects.create_user("rita", password="secret1234")

        def story(title, text):
            return Story.objects.create(author=self.anna, title=title, content=f"<p>{text}</p>")

        liked = [story("a", "dragon castle wizard"), story("b", "wizard dragon sword")]
        disliked = story("c", "office printer meeting")
        new_match = story("d", "a young wizard meets a dragon")
        new_other = story("e", "another meeting about the printer")
        for item, value in ((liked[0], 5), (liked[1], 5), (disliked, 1)):
            Rating.objects.create(user=reader, story=item, value=value)
        mode, ids, _ = recommender.recommend_for(reader)
        self.assertEqual(mode, "personalised")
        self.assertEqual(ids[0], new_match.pk)
        self.assertNotIn(new_other.pk, ids)


class LanguageTests(BaseTest):
    def test_the_three_languages_are_there_and_a_story_can_have_several(self):
        names = [l["name"] for l in self.client.get("/api/languages/").data]
        self.assertEqual(names, ["English", "Russian", "Kyrgyz"])
        ids = [Language.objects.get(name=n).pk for n in ("Russian", "Kyrgyz")]
        self.login_as(self.anna)
        r = self.client.post("/api/stories/", {"title": "t", "content": "<p>x</p>", "languages": ids})
        self.assertEqual((r.status_code, r.data["language_names"]), (201, ["Russian", "Kyrgyz"]))
        found = self.client.get(f"/api/stories/?language={ids[1]}").data["results"]
        self.assertEqual([s["id"] for s in found], [r.data["id"]])

    def test_admins_edit_the_list(self):
        self.login_as(self.admin)
        r = self.client.post("/api/admin/languages/", {"name": "Türkçe"})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.client.post("/api/admin/languages/", {"name": "english"}).status_code, 400)
        self.assertEqual(self.client.delete(f"/api/admin/languages/{r.data['id']}/").status_code, 204)
        english = Language.objects.get(name="English")
        self.story.languages.add(english)
        self.assertEqual(self.client.delete(f"/api/admin/languages/{english.pk}/").status_code, 400)
        self.login_as(self.ben)
        self.assertEqual(self.client.post("/api/admin/languages/", {"name": "x"}).status_code, 403)


class ChapterTests(BaseTest):
    TWO = [{"title": "One", "content": "<p>first part</p>"}, {"title": "", "content": "<p>second part</p>"}]

    def publish(self, **extra):
        self.login_as(self.anna)
        data = {"title": "t", "chapters": self.TWO, **extra}
        return self.client.post("/api/stories/", data, format="json")

    def test_chapters_are_saved_in_order_and_the_full_text_holds_them_all(self):
        r = self.publish()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual([c["title"] for c in r.data["chapters"]], ["One", ""])
        for part in ("One", "first part", "second part"):
            self.assertIn(part, Story.objects.get(pk=r.data["id"]).content)
        listed = self.client.get("/api/stories/?mine=1").data["results"][0]
        self.assertEqual(listed["excerpt"], "first part")
        self.assertEqual((listed["chapter_count"], "chapters" in listed), (2, False))

    def test_an_edit_replaces_the_chapters_and_the_form_can_send_them_as_text(self):
        url = f"/api/stories/{self.publish().data['id']}/"
        three = self.TWO + [{"content": "<p>third</p><script>bad()</script>"}]
        r = self.client.put(url, {"title": "t", "chapters": json.dumps(three)}, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["chapter_count"], 3)
        self.assertNotIn("script", r.data["content"])
        r = self.client.put(url, {"title": "t", "content": "<p>one text</p>"})
        self.assertEqual([c["content"] for c in r.data["chapters"]], ["<p>one text</p>"])
        self.assertFalse(Chapter.objects.exists())

    def test_wrong_chapters_are_refused(self):
        self.login_as(self.anna)
        for chapters in ([], "text", [{"title": "a", "content": "<p> </p>"}], ["x"]):
            r = self.client.post("/api/stories/", {"title": "t", "chapters": chapters}, format="json")
            self.assertEqual(r.status_code, 400, chapters)
        self.assertEqual(self.client.post("/api/stories/", {"title": "t"}).status_code, 400)
        Setting.objects.create(key="story.max_chapters", value=1)
        self.assertEqual(self.publish().status_code, 400)

    def test_the_date_of_the_next_chapter(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        r = self.publish(status="coming_out", next_chapter_date=str(tomorrow))
        self.assertEqual(r.data["next_chapter_date"], str(tomorrow))
        url = f"/api/stories/{r.data['id']}/"
        past = str(tomorrow - timedelta(days=5))
        r = self.client.put(url, {"title": "t", "status": "coming_out", "next_chapter_date": past})
        self.assertEqual(r.status_code, 400)
        r = self.client.put(url, {"title": "t", "status": "done", "next_chapter_date": str(tomorrow)})
        self.assertIsNone(r.data["next_chapter_date"])


class PaginationTests(BaseTest):
    def setUp(self):
        super().setUp()
        Setting.objects.create(key="list.page_size", value=2)
        for number in (2, 3, 4, 5):
            Story.objects.create(author=self.anna, title=f"Story {number}", content="<p>x</p>")

    def test_stories_come_in_pages_without_gaps(self):
        pages = [self.client.get(f"/api/stories/?page={n}").data for n in (1, 2, 3)]
        self.assertEqual((pages[0]["count"], pages[0]["pages"], len(pages[0]["results"])), (5, 3, 2))
        titles = [story["title"] for page in pages for story in page["results"]]
        self.assertEqual(titles, ["Story 5", "Story 4", "Story 3", "Story 2", "Anna story"])
        self.assertEqual(self.client.get("/api/stories/?page=last").data["page"], 3)

    def test_a_page_that_does_not_exist(self):
        for wanted in ("4", "0", "two"):
            self.assertEqual(self.client.get(f"/api/stories/?page={wanted}").status_code, 404)

    def test_the_filters_stay_on_every_page(self):
        data = self.client.get("/api/stories/?search=story ").data
        self.assertEqual((data["count"], data["pages"]), (5, 3))
        data = self.client.get("/api/stories/?search=Story 5").data
        self.assertEqual((data["count"], data["pages"]), (1, 1))

    def test_the_author_page_and_following(self):
        author = self.client.get("/api/authors/anna/?page=3").data["stories"]
        self.assertEqual([story["title"] for story in author["results"]], ["Anna story"])
        self.login_as(self.ben)
        self.client.put("/api/authors/anna/follow/")
        anna = self.client.get("/api/following/").data["results"][0]
        self.assertEqual([story["title"] for story in anna["stories"]], ["Story 5", "Story 4", "Story 3"])

    def test_notifications_are_counted_on_all_pages(self):
        for number in range(3):
            Notification.objects.create(user=self.ben, story=self.story, text=f"n{number}")
        self.login_as(self.ben)
        data = self.client.get("/api/notifications/?page=2").data
        self.assertEqual((data["unread"], data["count"], len(data["results"])), (3, 3, 1))

    def test_a_reply_stays_on_the_page_of_its_comment(self):
        first, second, third = [Comment.objects.create(story=self.story, author=self.ben, text=text)
                                for text in ("one", "two", "three")]
        Comment.objects.create(story=self.story, author=self.anna, text="reply", parent=first, answered=first)
        url = f"/api/stories/{self.story.pk}/comments/"
        data = self.client.get(url).data
        self.assertEqual((data["count"], data["pages"]), (3, 2))  # replies do not count
        self.assertEqual([c["text"] for c in data["results"]], ["one", "two", "reply"])
        self.assertEqual([c["text"] for c in self.client.get(url + "?page=2").data["results"]], ["three"])


class CopyTests(BaseTest):
    """A story copied from another author waits for a moderator. The rule comes with a migration."""
    TEXT = ("Aida walked along the shore of Issyk-Kul before sunrise and counted the boats that "
            "had not come home. Her grandfather used to say that the lake keeps what it wants "
            "and returns the rest in spring. She did not believe him until the morning she found "
            "his old blue cap floating beside the pier, dry on top and cold underneath.")

    def publish(self, user, text, title="t"):
        self.login_as(user)
        r = self.client.post("/api/stories/", {"title": title, "content": f"<p>{text}</p>"})
        self.assertEqual(r.status_code, 201, r.data)
        return Story.objects.get(pk=r.data["id"])

    def test_a_copy_with_small_changes_is_held_and_can_be_compared(self):
        original = self.publish(self.anna, self.TEXT, "The cap")
        self.assertEqual(original.state, "public")
        copy = self.publish(self.ben, self.TEXT.replace("Aida", "Dana").replace("blue", "red"), "Mine")
        self.assertEqual(copy.state, "in_review")
        decision = copy.decisions.get()
        self.assertEqual((decision.winner, decision.source), ("copied_story", original))
        self.assertGreaterEqual(decision.facts["story.copy_percent"], 60)

        self.login_as(self.admin)
        waiting = self.client.get("/api/admin/reviews/").data[0]["held_by"]
        self.assertEqual((waiting["reasons"], waiting["source"]["title"]), (["copy"], "The cap"))
        r = self.client.get(f"/api/admin/stories/{copy.pk}/compare/")
        self.assertEqual(r.data["source"]["author"], "anna")
        shared = [piece for p in r.data["story"]["paragraphs"] for piece, same in p if same]
        self.assertIn("counted the boats that had not come home", " ".join(shared))
        self.assertNotIn("Dana", " ".join(shared))
        self.login_as(self.ben)
        self.assertEqual(self.client.get(f"/api/admin/stories/{copy.pk}/compare/").status_code, 403)

    def test_own_stories_same_topic_and_short_texts_are_not_copies(self):
        self.publish(self.anna, self.TEXT)
        self.assertEqual(self.publish(self.anna, self.TEXT).state, "public")
        other = ("The lake was quiet when the fishermen returned, and nobody on the pier spoke about "
                 "the boats. Aida sold tea to tourists all summer and only in winter thought about "
                 "her grandfather, who had taught her to swim near the old wooden steps by the school.")
        self.assertEqual(self.publish(self.ben, other).state, "public")
        short = "Once upon a time there was a small house by the sea and nobody lived there."
        self.publish(self.anna, short)
        self.assertEqual(self.publish(self.ben, short).state, "public")

    def test_editing_the_original_later_does_not_hold_it(self):
        original = self.publish(self.anna, self.TEXT)
        copy = self.publish(self.ben, self.TEXT)
        self.login_as(self.admin)
        self.client.post(f"/api/admin/stories/{copy.pk}/approve/")
        self.login_as(self.anna)
        self.client.put(f"/api/stories/{original.pk}/", {"title": "t", "content": f"<p>{self.TEXT} The end.</p>"})
        original.refresh_from_db()
        self.assertEqual(original.state, "public")

    def test_the_admin_sets_the_limit_in_the_rule_and_can_try_it_first(self):
        rule = PolicyRule.objects.get(name="copied_story")
        rule.text = rule.text.replace(">= 60", ">= 100")
        rule.save()
        self.publish(self.anna, self.TEXT)
        self.assertEqual(self.publish(self.ben, self.TEXT.replace("Aida", "Dana")).state, "public")
        self.login_as(self.admin)
        r = self.client.post("/api/admin/rules/test/",
                             {"text": rule.text.replace(">= 100", ">= 60"), "id": rule.pk})
        self.assertEqual(r.data["matched"], 1, r.data)

