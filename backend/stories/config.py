"""Settings an administrator can change on the Settings page, instead of numbers in the code.

A row is only saved once someone changes a value; until then the default counts.
"""
from .models import Setting

# key -> (what it means, default, smallest, largest)
SETTINGS = {
    "recommend.min_ratings": ("Stories a reader must rate to get personal recommendations", 3, 1, 50),
    "recommend.min_shared_raters": ("Readers two stories must share to count as similar", 2, 1, 50),
    "recommend.count": ("Stories shown on the Recommended page", 10, 1, 50),
    "recommend.top_min_ratings": ("Ratings a story needs to appear in the top-rated list", 2, 1, 50),
    "recommend.text_weight_ratings": ("Ratings a story needs before readers' ratings count as much as its text", 5, 1, 50),
    "story.max_chapters": ("Most chapters a story can have", 50, 1, 200),
    "upload.max_image_mb": ("Largest cover or avatar image, in MB", 2, 1, 10),
    "ai.suggest_genres": ("Suggest genres with AI (1 = yes, 0 = no)", 1, 0, 1),
    "ai.genre_min_percent": ("How sure the AI must be to suggest a genre, in percent", 60, 1, 100),
    "list.page_size": ("Items shown on one page of a long list", 12, 1, 100),
    "comment.max_length": ("Longest comment, in characters", 2000, 100, 10000),
}


def get(key):
    saved = Setting.objects.filter(key=key).values_list("value", flat=True).first()
    return SETTINGS[key][1] if saved is None else saved


def values():
    saved = dict(Setting.objects.values_list("key", "value"))
    return {key: saved.get(key, spec[1]) for key, spec in SETTINGS.items()}
