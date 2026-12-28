"""The words a rule may use. To add a fact, an event or an action, add it here."""

NUMBER, TEXT, YES_NO = "number", "text", "yes/no"
TEXT_LIST, NUMBER_LIST = "list of texts", "list of numbers"

EVENTS = {"story.publish", "comment.create", "report.create"}

FACTS = {
    "story.words": NUMBER,
    "comment.words": NUMBER,
    "reports.count": NUMBER,  # reports on the comment since an admin last approved it
    "story.genres": TEXT_LIST,
    "story.copy_percent": NUMBER,  # 0 to 100: likeness to an earlier story of another author
    "author.story_count": NUMBER,  # earlier public stories
    "author.account_age_days": NUMBER,
    "author.average_rating": NUMBER,  # missing while the author has no ratings
    "ai.toxicity": NUMBER,  # 0 to 1, from the AI check; missing when it could not run
    "ai.spam": NUMBER,  # 0 to 1: advertising, scams, meaningless repetition
    "ai.genres": TEXT_LIST,  # genres the AI thinks fit the story
    "ai.status": TEXT,  # "ok", "partial" or "unavailable"; missing when the check is off
}

# Which facts each event has. author.* and ai.* exist for every event.
ONLY_IN = {
    "story.words": {"story.publish"},
    "story.genres": {"story.publish"},
    "story.copy_percent": {"story.publish"},
    "ai.genres": {"story.publish"},
    "comment.words": {"comment.create", "report.create"},
    "reports.count": {"report.create"},
}

# A bigger number is stricter. It settles a tie between rules with the same priority.
ACTIONS = {"HOLD_FOR_REVIEW": 1, "HIDE": 2}
